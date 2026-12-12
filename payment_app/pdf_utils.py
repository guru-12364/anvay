from io import BytesIO
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.pdfgen import canvas


PRIMARY_GREEN = colors.HexColor('#1b4332')
ACCENT_GREEN = colors.HexColor('#2d6a4f')
LIGHT_BG = colors.HexColor('#f1f8f4')
BORDER_GRAY = colors.HexColor('#d8e2dc')


def _draw_header(c, title_text: str, doc_no: str, date_str: str):
    width, height = A4
    c.setFillColor(PRIMARY_GREEN)
    c.rect(0, height - 34 * mm, width, 34 * mm, fill=True, stroke=False)

    c.setFillColor(colors.white)
    c.setFont('Helvetica-Bold', 20)
    c.drawString(20 * mm, height - 16 * mm, 'ANVAY')
    c.setFont('Helvetica', 9.5)
    c.drawString(20 * mm, height - 22 * mm, 'Online Plant Nursery & Gardening Services Platform')

    c.setFont('Helvetica-Bold', 14)
    c.drawRightString(width - 20 * mm, height - 15 * mm, title_text)
    c.setFont('Helvetica', 9.5)
    c.drawRightString(width - 20 * mm, height - 21 * mm, f'Ref: {doc_no}')
    c.drawRightString(width - 20 * mm, height - 26 * mm, f'Date: {date_str}')


def generate_receipt_pdf(payment) -> BytesIO:
    """Generate a downloadable PDF Payment Receipt using ReportLab."""
    buffer = BytesIO()
    c = canvas.Canvas(buffer, pagesize=A4)
    width, height = A4

    meta = getattr(payment, 'meta', None)
    receipt_no = meta.receipt_no if meta else f'REC-{payment.pay_id:05d}'
    order = payment.o_id
    customer = payment.c_id
    product = order.p_id
    gardener = product.g_id

    _draw_header(c, 'PAYMENT RECEIPT', receipt_no, str(payment.pay_date))

    y = height - 48 * mm
    c.setFillColor(colors.black)
    c.setFont('Helvetica-Bold', 11)
    c.drawString(20 * mm, y, 'Billed To (Customer)')
    c.drawString(110 * mm, y, 'Transaction Details')

    c.setFont('Helvetica', 9.5)
    y -= 6 * mm
    c.drawString(20 * mm, y, f'Name: {customer.c_name}')
    c.drawString(110 * mm, y, f'Payment ID: #{payment.pay_id}')
    y -= 5 * mm
    c.drawString(20 * mm, y, f'Phone: {customer.c_phone}')
    c.drawString(110 * mm, y, f'Method: {payment.pay_method}')
    y -= 5 * mm
    c.drawString(20 * mm, y, f'Email: {customer.c_email}')
    c.drawString(110 * mm, y, f'Status: {payment.pay_status}')
    y -= 5 * mm
    c.drawString(20 * mm, y, f'Address: {customer.c_addrs[:48]}')
    if meta and meta.razorpay_payment_id:
        c.drawString(110 * mm, y, f'Gateway Ref: {meta.razorpay_payment_id}')

    y -= 14 * mm
    c.setFillColor(LIGHT_BG)
    c.rect(20 * mm, y - 2 * mm, width - 40 * mm, 9 * mm, fill=True, stroke=False)
    c.setFillColor(PRIMARY_GREEN)
    c.setFont('Helvetica-Bold', 9.5)
    c.drawString(23 * mm, y + 1 * mm, 'Order / Track No')
    c.drawString(62 * mm, y + 1 * mm, 'Product / Nursery')
    c.drawRightString(145 * mm, y + 1 * mm, 'Qty')
    c.drawRightString(186 * mm, y + 1 * mm, 'Amount (INR)')

    y -= 10 * mm
    c.setFillColor(colors.black)
    c.setFont('Helvetica', 9.5)
    c.drawString(23 * mm, y, f'#{order.o_id} ({order.o_track_no or "-"})')
    c.drawString(62 * mm, y, f'{product.p_name} - {gardener.g_business_name}')
    c.drawRightString(145 * mm, y, str(order.o_quantity))
    c.drawRightString(186 * mm, y, f'Rs. {payment.pay_amount:.2f}')

    y -= 8 * mm
    c.setStrokeColor(BORDER_GRAY)
    c.line(20 * mm, y, width - 20 * mm, y)

    y -= 9 * mm
    c.setFont('Helvetica-Bold', 11)
    c.setFillColor(PRIMARY_GREEN)
    c.drawRightString(155 * mm, y, 'Total Paid:')
    c.drawRightString(186 * mm, y, f'Rs. {payment.pay_amount:.2f}')

    if meta and meta.method_detail:
        y -= 10 * mm
        c.setFillColor(colors.HexColor('#495057'))
        c.setFont('Helvetica', 8.5)
        c.drawString(20 * mm, y, f'Payment Note: {meta.method_detail}')

    c.setFillColor(ACCENT_GREEN)
    c.setFont('Helvetica-Oblique', 9)
    c.drawCentredString(width / 2, 20 * mm, 'Thank you for growing green with Anvay! Computer-generated receipt.')

    c.showPage()
    c.save()
    buffer.seek(0)
    return buffer


def generate_invoice_pdf(order) -> BytesIO:
    """Generate an official downloadable PDF Invoice for an Order using ReportLab."""
    buffer = BytesIO()
    c = canvas.Canvas(buffer, pagesize=A4)
    width, height = A4

    product = order.p_id
    gardener = product.g_id
    customer = order.c_id
    payment = order.payments.order_by('-pay_id').first()
    invoice_no = f'INV-{order.o_id:05d}'

    _draw_header(c, 'OFFICIAL INVOICE', invoice_no, str(order.o_date))

    y = height - 48 * mm
    c.setFillColor(colors.black)
    c.setFont('Helvetica-Bold', 11)
    c.drawString(20 * mm, y, 'Sold By (Nursery)')
    c.drawString(110 * mm, y, 'Billed & Shipped To')

    c.setFont('Helvetica', 9.5)
    y -= 6 * mm
    c.drawString(20 * mm, y, f'Nursery: {gardener.g_business_name}')
    c.drawString(110 * mm, y, f'Customer: {customer.c_name}')
    y -= 5 * mm
    c.drawString(20 * mm, y, f'Seller: {gardener.g_name}')
    c.drawString(110 * mm, y, f'Phone: {customer.c_phone}')
    y -= 5 * mm
    c.drawString(20 * mm, y, f'GSTIN: {gardener.g_gst_no or "Unregistered / Exempt"}')
    c.drawString(110 * mm, y, f'Email: {customer.c_email}')
    y -= 5 * mm
    c.drawString(20 * mm, y, f'Address: {gardener.g_addrs[:42]}')
    c.drawString(110 * mm, y, f'Address: {customer.c_addrs[:42]}')

    y -= 12 * mm
    c.setFont('Helvetica-Bold', 9.5)
    c.drawString(20 * mm, y, f'Tracking No: {order.o_track_no or "Pending"}')
    c.drawString(85 * mm, y, f'Order Status: {order.o_status}')
    c.drawString(145 * mm, y, f'Payment: {payment.pay_status if payment else "Unpaid"}')

    y -= 12 * mm
    c.setFillColor(LIGHT_BG)
    c.rect(20 * mm, y - 2 * mm, width - 40 * mm, 9 * mm, fill=True, stroke=False)
    c.setFillColor(PRIMARY_GREEN)
    c.setFont('Helvetica-Bold', 9.5)
    c.drawString(23 * mm, y + 1 * mm, 'Item')
    c.drawString(82 * mm, y + 1 * mm, 'Category')
    c.drawRightString(125 * mm, y + 1 * mm, 'Unit Price')
    c.drawRightString(148 * mm, y + 1 * mm, 'Qty')
    c.drawRightString(186 * mm, y + 1 * mm, 'Line Total')

    y -= 10 * mm
    c.setFillColor(colors.black)
    c.setFont('Helvetica', 9.5)
    c.drawString(23 * mm, y, product.p_name)
    c.drawString(82 * mm, y, product.p_category)
    c.drawRightString(125 * mm, y, f'Rs. {product.p_price:.2f}')
    c.drawRightString(148 * mm, y, str(order.o_quantity))
    c.drawRightString(186 * mm, y, f'Rs. {order.o_total_amt:.2f}')

    y -= 8 * mm
    c.setStrokeColor(BORDER_GRAY)
    c.line(20 * mm, y, width - 20 * mm, y)

    y -= 9 * mm
    c.setFont('Helvetica-Bold', 11)
    c.setFillColor(PRIMARY_GREEN)
    c.drawRightString(155 * mm, y, 'Grand Total (INR):')
    c.drawRightString(186 * mm, y, f'Rs. {order.o_total_amt:.2f}')

    c.setFillColor(ACCENT_GREEN)
    c.setFont('Helvetica-Oblique', 9)
    c.drawCentredString(width / 2, 20 * mm, 'Anvay Official Tax Invoice — Verified Botanical Marketplace.')

    c.showPage()
    c.save()
    buffer.seek(0)
    return buffer
