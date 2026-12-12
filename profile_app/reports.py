from datetime import date, datetime, timedelta
from decimal import Decimal
from io import BytesIO

from django.db.models import Count, Sum
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.pdfgen import canvas

from chatbot_app.models import AIChatbot, ChatHistory
from order_app.models import ORDER_STATUS_CHOICES, Order
from payment_app.models import PAYMENT_METHOD_CHOICES, Payment
from payment_app.pdf_utils import ACCENT_GREEN, BORDER_GRAY, LIGHT_BG, PRIMARY_GREEN, _draw_header
from product_app.models import Product
from profile_app.models import AccountVerification, Customer, Gardener


def resolve_report_period(period: str, start_str: str = '', end_str: str = ''):
    """Parse and validate report timeframe filters; returns (period_key, start_date, end_date, label, error)."""
    today = date.today()
    period = (period or 'all').strip().lower()
    if period == 'today':
        return 'today', today, today, f'Today ({today.strftime("%d %b %Y")})', None
    if period == '7d':
        start = today - timedelta(days=6)
        return '7d', start, today, f'Last 7 Days ({start.strftime("%d %b")} – {today.strftime("%d %b %Y")})', None
    if period == '30d':
        start = today - timedelta(days=29)
        return '30d', start, today, f'Last 30 Days ({start.strftime("%d %b")} – {today.strftime("%d %b %Y")})', None
    if period == 'custom' and start_str and end_str:
        try:
            start = datetime.strptime(start_str.strip(), '%Y-%m-%d').date()
            end = datetime.strptime(end_str.strip(), '%Y-%m-%d').date()
            if start > end:
                return 'all', None, None, 'All Time', 'Start date cannot be later than end date.'
            if (end - start).days > 3650:
                return 'all', None, None, 'All Time', 'Custom range cannot exceed 10 years.'
            return 'custom', start, end, f'{start.strftime("%d %b %Y")} – {end.strftime("%d %b %Y")}', None
        except ValueError:
            return 'all', None, None, 'All Time', 'Please select valid Start and End dates (YYYY-MM-DD).'
    return 'all', None, None, 'All Time (Complete Platform History)', None


def build_admin_report_context(period: str = 'all', start_str: str = '', end_str: str = '') -> dict:
    """Build plain-English executive metrics, breakdowns, and action lists for Admin Dashboard & PDF."""
    period_key, start_date, end_date, period_label, period_error = resolve_report_period(
        period, start_str, end_str
    )

    orders_qs = Order.objects.select_related('c_id', 'p_id', 'p_id__g_id')
    payments_qs = Payment.objects.select_related('o_id', 'o_id__p_id', 'o_id__p_id__g_id', 'c_id')
    if start_date and end_date:
        orders_qs = orders_qs.filter(o_date__gte=start_date, o_date__lte=end_date)
        payments_qs = payments_qs.filter(pay_date__gte=start_date, pay_date__lte=end_date)

    paid_qs = payments_qs.filter(pay_status='Paid')
    refunded_qs = payments_qs.filter(pay_status='Refunded')

    gross_paid = paid_qs.aggregate(total=Sum('pay_amount'))['total'] or Decimal('0.00')
    refunded_amt = refunded_qs.aggregate(total=Sum('pay_amount'))['total'] or Decimal('0.00')
    net_revenue = gross_paid - refunded_amt
    paid_count = paid_qs.count()
    refund_count = refunded_qs.count()

    total_orders = orders_qs.count()
    delivered_count = orders_qs.filter(o_status='Delivered').count()
    cancelled_count = orders_qs.filter(o_status='Cancelled').count()
    active_orders_count = orders_qs.exclude(o_status__in=['Delivered', 'Cancelled']).count()
    fulfillable = max(total_orders - cancelled_count, 0)
    fulfillment_rate = round((delivered_count / fulfillable) * 100, 1) if fulfillable else 0.0
    avg_order_value = (gross_paid / paid_count).quantize(Decimal('0.01')) if paid_count else Decimal('0.00')

    status_breakdown = []
    for status_key, _ in ORDER_STATUS_CHOICES:
        cnt = orders_qs.filter(o_status=status_key).count()
        pct = round((cnt / total_orders) * 100, 1) if total_orders else 0.0
        status_breakdown.append({'status': status_key, 'count': cnt, 'share_pct': pct})

    payment_methods = []
    for method_key, method_label in PAYMENT_METHOD_CHOICES:
        m_qs = paid_qs.filter(pay_method=method_key)
        m_cnt = m_qs.count()
        m_amt = m_qs.aggregate(total=Sum('pay_amount'))['total'] or Decimal('0.00')
        m_pct = round(float(m_amt / gross_paid) * 100, 1) if gross_paid > 0 else 0.0
        if m_cnt > 0 or method_key in ('UPI', 'Card', 'NetBanking'):
            payment_methods.append(
                {
                    'method': method_key,
                    'label': method_label,
                    'count': m_cnt,
                    'amount': m_amt,
                    'share_pct': m_pct,
                }
            )
    payment_methods.sort(key=lambda item: item['amount'], reverse=True)

    top_products = list(
        paid_qs.values('o_id__p_id', 'o_id__p_id__p_name', 'o_id__p_id__p_category', 'o_id__p_id__g_id__g_business_name')
        .annotate(units=Sum('o_id__o_quantity'), revenue=Sum('pay_amount'), txns=Count('pay_id'))
        .order_by('-revenue', '-units')[:5]
    )

    top_nurseries = list(
        paid_qs.values('o_id__p_id__g_id', 'o_id__p_id__g_id__g_business_name', 'o_id__p_id__g_id__g_name')
        .annotate(orders_count=Count('o_id', distinct=True), revenue=Sum('pay_amount'))
        .order_by('-revenue', '-orders_count')[:5]
    )

    low_stock_products = list(
        Product.objects.select_related('g_id')
        .filter(p_stock__lte=5)
        .order_by('p_stock', 'p_name')[:8]
    )
    pending_approvals_count = Product.objects.filter(is_approved=False).count()
    approved_products_count = Product.objects.filter(is_approved=True).count()
    total_gardeners = Gardener.objects.count()
    verified_gardeners = AccountVerification.objects.filter(role='Gardener', is_verified=True).count()
    total_customers = Customer.objects.count()
    verified_customers = AccountVerification.objects.filter(role='Customer', is_verified=True).count()

    lead_method = payment_methods[0] if payment_methods and payment_methods[0]['count'] > 0 else None
    insights = []
    insights.append(
        f"Net collected revenue for {period_label.lower()} is Rs. {net_revenue:.2f} "
        f"(Rs. {gross_paid:.2f} paid across {paid_count} transaction(s), less Rs. {refunded_amt:.2f} refunded)."
    )
    if total_orders:
        insights.append(
            f"{total_orders} total order(s): {delivered_count} delivered ({fulfillment_rate}% completion rate among active/completed orders), "
            f"{active_orders_count} currently in progress, and {cancelled_count} cancelled."
        )
    else:
        insights.append('No orders were placed during the selected date range.')
    if lead_method:
        insights.append(
            f"Most popular payment mode is {lead_method['method']} with {lead_method['count']} payment(s) "
            f"totaling Rs. {lead_method['amount']:.2f} ({lead_method['share_pct']}% of gross paid revenue)."
        )
    insights.append(
        f"Action items: {pending_approvals_count} product listing(s) awaiting Admin approval and "
        f"{len(low_stock_products)} catalog item(s) at low stock (5 units or fewer)."
    )

    return {
        'period': period_key,
        'start_date': start_date.isoformat() if start_date else '',
        'end_date': end_date.isoformat() if end_date else '',
        'period_label': period_label,
        'period_error': period_error,
        'generated_on': date.today(),
        'gross_paid': gross_paid,
        'refunded_amt': refunded_amt,
        'net_revenue': net_revenue,
        'paid_count': paid_count,
        'refund_count': refund_count,
        'avg_order_value': avg_order_value,
        'total_orders': total_orders,
        'delivered_count': delivered_count,
        'cancelled_count': cancelled_count,
        'active_orders_count': active_orders_count,
        'fulfillment_rate': fulfillment_rate,
        'status_breakdown': status_breakdown,
        'payment_methods': payment_methods,
        'top_products': top_products,
        'top_nurseries': top_nurseries,
        'low_stock_products': low_stock_products,
        'pending_approvals_count': pending_approvals_count,
        'approved_products_count': approved_products_count,
        'total_products_count': approved_products_count + pending_approvals_count,
        'total_gardeners': total_gardeners,
        'verified_gardeners': verified_gardeners,
        'total_customers': total_customers,
        'verified_customers': verified_customers,
        'chatbot_rules_count': AIChatbot.objects.count(),
        'chat_logs_count': ChatHistory.objects.count(),
        'recent_payments': list(payments_qs.order_by('-pay_id')[:6]),
        'insights': insights,
    }


def generate_admin_report_pdf(report: dict) -> BytesIO:
    """Render an easily understandable A4 Executive Summary PDF for the Admin Dashboard."""
    buffer = BytesIO()
    c = canvas.Canvas(buffer, pagesize=A4)
    width, height = A4

    def draw_section_title(y_pos, text):
        c.setFillColor(PRIMARY_GREEN)
        c.setFont('Helvetica-Bold', 11.5)
        c.drawString(18 * mm, y_pos, text)
        c.setStrokeColor(BORDER_GRAY)
        c.line(18 * mm, y_pos - 2 * mm, width - 18 * mm, y_pos - 2 * mm)
        return y_pos - 7 * mm

    def ensure_space(y_pos, needed_mm=28):
        if y_pos < needed_mm * mm:
            c.setFillColor(ACCENT_GREEN)
            c.setFont('Helvetica-Oblique', 8.5)
            c.drawCentredString(width / 2, 12 * mm, 'Anvay Platform Executive Report — Continued on next page')
            c.showPage()
            _draw_header(c, 'EXECUTIVE REPORT (CONT.)', f"Period: {report['period_label']}", str(report['generated_on']))
            return height - 44 * mm
        return y_pos

    _draw_header(c, 'PLATFORM EXECUTIVE REPORT', report['period_label'][:34], str(report['generated_on']))
    y = height - 44 * mm

    # 1. KPI Summary Strip
    card_w = (width - 36 * mm - 9 * mm) / 4
    kpis = [
        ('Net Revenue', f"Rs. {report['net_revenue']:.2f}", f"{report['paid_count']} paid / {report['refund_count']} refund"),
        ('Total Orders', str(report['total_orders']), f"{report['fulfillment_rate']}% delivered"),
        ('Active Users', str(report['total_customers'] + report['total_gardeners']), f"{report['verified_gardeners']}/{report['total_gardeners']} Nurseries verified"),
        ('Inventory Alerts', str(report['pending_approvals_count'] + len(report['low_stock_products'])), f"{report['pending_approvals_count']} pending / {len(report['low_stock_products'])} low stock"),
    ]
    for idx, (label, val, sub) in enumerate(kpis):
        x = 18 * mm + idx * (card_w + 3 * mm)
        c.setFillColor(LIGHT_BG)
        c.setStrokeColor(BORDER_GRAY)
        c.roundRect(x, y - 20 * mm, card_w, 22 * mm, 2 * mm, fill=True, stroke=True)
        c.setFillColor(colors.HexColor('#495057'))
        c.setFont('Helvetica', 8)
        c.drawString(x + 3 * mm, y - 4 * mm, label)
        c.setFillColor(PRIMARY_GREEN)
        c.setFont('Helvetica-Bold', 12)
        c.drawString(x + 3 * mm, y - 11 * mm, val[:18])
        c.setFillColor(colors.HexColor('#6c757d'))
        c.setFont('Helvetica', 7.5)
        c.drawString(x + 3 * mm, y - 17 * mm, sub[:26])

    y -= 29 * mm

    # 2. Plain-English Key Takeaways
    y = draw_section_title(y, '1. Executive Summary (At-a-Glance Highlights)')
    c.setFont('Helvetica', 9.2)
    c.setFillColor(colors.black)
    for line in report['insights']:
        y = ensure_space(y, 24)
        words = line.split()
        cur = '- '
        for w in words:
            if len(cur) + len(w) + 1 <= 96:
                cur = f'{cur}{w} '
            else:
                c.drawString(20 * mm, y, cur.strip())
                y -= 4.6 * mm
                cur = '  ' + w + ' '
        if cur.strip():
            c.drawString(20 * mm, y, cur.strip())
            y -= 5.5 * mm

    y -= 3 * mm

    # 3. Payment Method Breakdown & Order Status Breakdown
    y = ensure_space(y, 45)
    y = draw_section_title(y, '2. Payment Methods & Order Fulfillment Breakdown')
    c.setFillColor(LIGHT_BG)
    c.rect(18 * mm, y - 2 * mm, width - 36 * mm, 7 * mm, fill=True, stroke=False)
    c.setFillColor(PRIMARY_GREEN)
    c.setFont('Helvetica-Bold', 9)
    c.drawString(21 * mm, y, 'Payment Method')
    c.drawRightString(85 * mm, y, 'Paid Txns')
    c.drawRightString(125 * mm, y, 'Amount (INR)')
    c.drawRightString(185 * mm, y, 'Revenue Share')
    y -= 7 * mm

    c.setFont('Helvetica', 9)
    c.setFillColor(colors.black)
    for row in report['payment_methods']:
        c.drawString(21 * mm, y, row['label'])
        c.drawRightString(85 * mm, y, str(row['count']))
        c.drawRightString(125 * mm, y, f"Rs. {row['amount']:.2f}")
        c.drawRightString(185 * mm, y, f"{row['share_pct']}%")
        y -= 5.5 * mm

    y -= 4 * mm
    c.setFillColor(LIGHT_BG)
    c.rect(18 * mm, y - 2 * mm, width - 36 * mm, 7 * mm, fill=True, stroke=False)
    c.setFillColor(PRIMARY_GREEN)
    c.setFont('Helvetica-Bold', 9)
    c.drawString(21 * mm, y, 'Order Status')
    c.drawRightString(115 * mm, y, 'Order Count')
    c.drawRightString(185 * mm, y, 'Share of Total Orders')
    y -= 7 * mm

    c.setFont('Helvetica', 9)
    c.setFillColor(colors.black)
    for row in report['status_breakdown']:
        c.drawString(21 * mm, y, row['status'])
        c.drawRightString(115 * mm, y, str(row['count']))
        c.drawRightString(185 * mm, y, f"{row['share_pct']}%")
        y -= 5.5 * mm

    y -= 4 * mm

    # 4. Top Performing Nurseries & Best-Selling Products
    y = ensure_space(y, 45)
    y = draw_section_title(y, '3. Top Performing Nurseries & Best-Selling Products')
    if report['top_nurseries']:
        c.setFont('Helvetica-Bold', 9)
        c.setFillColor(PRIMARY_GREEN)
        c.drawString(21 * mm, y, 'Nursery / Business')
        c.drawRightString(125 * mm, y, 'Paid Orders')
        c.drawRightString(185 * mm, y, 'Paid Revenue')
        y -= 5.5 * mm
        c.setFont('Helvetica', 9)
        c.setFillColor(colors.black)
        for g in report['top_nurseries']:
            c.drawString(21 * mm, y, f"{g['o_id__p_id__g_id__g_business_name']} ({g['o_id__p_id__g_id__g_name']})"[:52])
            c.drawRightString(125 * mm, y, str(g['orders_count']))
            c.drawRightString(185 * mm, y, f"Rs. {g['revenue']:.2f}")
            y -= 5 * mm
    else:
        c.setFont('Helvetica', 9)
        c.setFillColor(colors.HexColor('#6c757d'))
        c.drawString(21 * mm, y, 'No paid nursery revenue recorded in this period.')
        y -= 6 * mm

    y -= 3 * mm
    if report['top_products']:
        y = ensure_space(y, 35)
        c.setFont('Helvetica-Bold', 9)
        c.setFillColor(PRIMARY_GREEN)
        c.drawString(21 * mm, y, 'Top Product (Category)')
        c.drawRightString(125 * mm, y, 'Units Sold')
        c.drawRightString(185 * mm, y, 'Revenue')
        y -= 5.5 * mm
        c.setFont('Helvetica', 9)
        c.setFillColor(colors.black)
        for prod in report['top_products']:
            c.drawString(21 * mm, y, f"{prod['o_id__p_id__p_name']} ({prod['o_id__p_id__p_category']})"[:52])
            c.drawRightString(125 * mm, y, str(prod['units']))
            c.drawRightString(185 * mm, y, f"Rs. {prod['revenue']:.2f}")
            y -= 5 * mm

    y -= 4 * mm
    y = ensure_space(y, 35)
    y = draw_section_title(y, '4. Inventory Attention List (Stock <= 5 Units)')
    if report['low_stock_products']:
        c.setFont('Helvetica', 9)
        c.setFillColor(colors.black)
        for item in report['low_stock_products']:
            y = ensure_space(y, 20)
            stock_label = 'OUT OF STOCK' if item.p_stock == 0 else f'{item.p_stock} left'
            approval_label = 'Approved' if item.is_approved else 'Pending Approval'
            c.drawString(21 * mm, y, f"- {item.p_name} ({item.g_id.g_business_name}) — {stock_label} [{approval_label}]")
            y -= 5 * mm
    else:
        c.setFont('Helvetica', 9)
        c.setFillColor(ACCENT_GREEN)
        c.drawString(21 * mm, y, 'All catalog items are well-stocked (> 5 units).')

    c.setFillColor(ACCENT_GREEN)
    c.setFont('Helvetica-Oblique', 8.5)
    c.drawCentredString(width / 2, 14 * mm, 'Anvay Botanical Marketplace — Admin Executive Summary Report (Generated Automatically)')
    c.showPage()
    c.save()
    buffer.seek(0)
    return buffer
