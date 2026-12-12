import csv
from decimal import Decimal
from django.contrib import messages
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Count, F, Q, Sum
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.csrf import ensure_csrf_cookie
from django.views.decorators.http import require_POST

from payment_app.gateway import get_razorpay_credentials
from payment_app.models import PAYMENT_METHOD_CHOICES, Payment
from product_app.models import Product
from profile_app.security import role_required
from profile_app.validators import TRACK_NO_RE, validate_address, validate_phone_number

from .models import ORDER_STATUS_CHOICES, Order
from .utils import build_cart_summary


@role_required('Customer')
def cart_view(request):
    """Display Customer's session-backed shopping cart."""
    items, grand_total = build_cart_summary(request)
    return render(
        request,
        'order_app/cart.html',
        {'items': items, 'grand_total': grand_total},
    )


@role_required('Customer')
@require_POST
def add_to_cart(request, p_id):
    """Add an approved product to the Customer's cart, validating stock."""
    product = get_object_or_404(Product, p_id=p_id, is_approved=True)
    if product.p_stock <= 0:
        messages.error(request, f'"{product.p_name}" is currently out of stock.')
        return redirect('product_detail', p_id=p_id)

    try:
        qty = int(request.POST.get('quantity', 1))
    except (TypeError, ValueError):
        messages.error(request, 'Please enter a valid whole-number quantity.')
        return redirect('product_detail', p_id=p_id)
    if qty < 1 or qty > 1000:
        messages.error(request, 'Quantity must be between 1 and 1,000.')
        return redirect('product_detail', p_id=p_id)

    cart = request.session.get('cart', {})
    current_qty = int(cart.get(str(p_id), 0))
    new_qty = current_qty + qty

    if new_qty > product.p_stock:
        new_qty = product.p_stock
        messages.warning(
            request,
            f'Adjusted quantity of "{product.p_name}" to available stock ({product.p_stock}).',
        )
    else:
        messages.success(request, f'Added {qty} x "{product.p_name}" to your cart.')

    cart[str(p_id)] = new_qty
    request.session['cart'] = cart
    request.session.modified = True
    return redirect(request.POST.get('next') or 'cart_view')


@role_required('Customer')
@require_POST
def update_cart(request, p_id):
    """Update item quantity in cart against available p_stock."""
    product = get_object_or_404(Product, p_id=p_id, is_approved=True)
    cart = request.session.get('cart', {})

    try:
        qty = int(request.POST.get('quantity', 1))
    except (TypeError, ValueError):
        messages.error(request, 'Please enter a valid whole-number quantity.')
        return redirect('cart_view')
    if qty > 1000:
        messages.error(request, 'Quantity cannot exceed 1,000 units per item.')
        return redirect('cart_view')

    if qty <= 0:
        cart.pop(str(p_id), None)
        messages.info(request, f'Removed "{product.p_name}" from cart.')
    elif qty > product.p_stock:
        cart[str(p_id)] = product.p_stock
        messages.warning(request, f'Only {product.p_stock} unit(s) of "{product.p_name}" available.')
    else:
        cart[str(p_id)] = qty
        messages.success(request, f'Updated "{product.p_name}" quantity to {qty}.')

    request.session['cart'] = cart
    request.session.modified = True
    return redirect('cart_view')


@role_required('Customer')
@require_POST
def remove_from_cart(request, p_id):
    """Remove a product from the cart."""
    cart = request.session.get('cart', {})
    cart.pop(str(p_id), None)
    request.session['cart'] = cart
    request.session.modified = True
    messages.info(request, 'Item removed from cart.')
    return redirect('cart_view')


@role_required('Customer')
@require_POST
def buy_now(request, p_id):
    """Add product to cart and redirect immediately to checkout."""
    product = get_object_or_404(Product, p_id=p_id, is_approved=True)
    if product.p_stock <= 0:
        messages.error(request, f'"{product.p_name}" is currently out of stock.')
        return redirect('product_detail', p_id=p_id)

    try:
        qty = int(request.POST.get('quantity', 1))
    except (TypeError, ValueError):
        messages.error(request, 'Please enter a valid whole-number quantity.')
        return redirect('product_detail', p_id=p_id)
    if qty < 1 or qty > 1000:
        messages.error(request, 'Quantity must be between 1 and 1,000.')
        return redirect('product_detail', p_id=p_id)
    qty = min(qty, product.p_stock)

    cart = request.session.get('cart', {})
    cart[str(p_id)] = qty
    request.session['cart'] = cart
    request.session.modified = True
    return redirect('checkout')


@role_required('Customer')
@ensure_csrf_cookie
def checkout_view(request):
    """Checkout page: save delivery details and redirect to Razorpay Gateway Page."""
    items, grand_total = build_cart_summary(request)
    if not items:
        messages.warning(request, 'Your cart is empty. Add plants or supplies before checkout.')
        return redirect('product_catalog')

    if request.method == 'POST':
        raw_phone = request.POST.get('c_phone', '').strip()
        raw_addrs = request.POST.get('c_addrs', '').strip()
        pay_method = request.POST.get('pay_method', 'UPI').strip()

        errors = []
        valid_methods = {m[0] for m in PAYMENT_METHOD_CHOICES}
        if pay_method not in valid_methods:
            errors.append('Please select a valid payment method.')

        try:
            validated_phone = validate_phone_number(raw_phone)
        except ValidationError as exc:
            validated_phone = raw_phone[:13]
            errors.extend(exc.messages)

        try:
            validated_addrs = validate_address(raw_addrs, label='Delivery address')
        except ValidationError as exc:
            validated_addrs = raw_addrs[:100]
            errors.extend(exc.messages)

        if errors:
            for err in errors:
                messages.error(request, err)
            key_id, key_secret = get_razorpay_credentials()
            return render(
                request,
                'order_app/checkout.html',
                {
                    'items': items,
                    'grand_total': grand_total,
                    'customer': request.actor,
                    'entered_phone': raw_phone,
                    'entered_addrs': raw_addrs,
                    'entered_pay_method': pay_method,
                    'razorpay_key_id': key_id,
                    'razorpay_live': bool(key_id and key_secret),
                    'amount_paise': int((grand_total * 100).quantize(Decimal('1'))),
                },
            )

        request.actor.c_phone = validated_phone
        request.actor.c_addrs = validated_addrs
        request.actor.save(update_fields=['c_phone', 'c_addrs'])

        request.session['preferred_pay_method'] = pay_method
        request.session.modified = True
        return redirect(f"{reverse('razorpay_gateway')}?method={pay_method}")

    key_id, key_secret = get_razorpay_credentials()
    return render(
        request,
        'order_app/checkout.html',
        {
            'items': items,
            'grand_total': grand_total,
            'customer': request.actor,
            'razorpay_key_id': key_id,
            'razorpay_live': bool(key_id and key_secret),
            'amount_paise': int((grand_total * 100).quantize(Decimal('1'))),
        },
    )


@role_required('Customer')
def customer_orders(request):
    """View Customer order history, tracking numbers, and statuses."""
    orders = (
        Order.objects.filter(c_id=request.actor)
        .select_related('p_id', 'p_id__g_id')
        .prefetch_related('payments')
        .order_by('-o_id')
    )
    return render(request, 'order_app/customer_orders.html', {'orders': orders})


@role_required('Customer', 'Gardener', 'Admin')
def order_detail(request, o_id):
    """Detailed tracking view for a single Order with role-scoped authorization."""
    order = get_object_or_404(
        Order.objects.select_related('c_id', 'p_id', 'p_id__g_id').prefetch_related('payments', 'payments__meta'),
        o_id=o_id,
    )
    role = request.actor_role
    actor = request.actor
    if role == 'Customer' and order.c_id_id != actor.c_id:
        messages.error(request, 'You can only view your own orders.')
        return redirect('customer_orders')
    if role == 'Gardener' and order.p_id.g_id_id != actor.g_id:
        messages.error(request, 'You can only view orders for your nursery products.')
        return redirect('gardener_orders')

    payment = order.payments.order_by('-pay_id').first()
    steps = ['Pending', 'Confirmed', 'Shipped', 'Delivered']
    current_step_idx = steps.index(order.o_status) if order.o_status in steps else -1

    return render(
        request,
        'order_app/order_detail.html',
        {
            'order': order,
            'payment': payment,
            'steps': steps,
            'current_step_idx': current_step_idx,
        },
    )


@role_required('Customer')
@require_POST
def cancel_order(request, o_id):
    """Cancel a Pending order and atomically restore product stock."""
    with transaction.atomic():
        order = get_object_or_404(Order.objects.select_for_update(), o_id=o_id, c_id=request.actor)
        if order.o_status != 'Pending':
            messages.error(request, f'Only Pending orders can be cancelled (current: {order.o_status}).')
            return redirect('order_detail', o_id=o_id)

        Product.objects.filter(p_id=order.p_id_id).update(p_stock=F('p_stock') + order.o_quantity)
        order.o_status = 'Cancelled'
        order.save(update_fields=['o_status'])

    messages.success(
        request,
        f'Order #{order.o_id} ({order.o_track_no}) cancelled and {order.o_quantity} unit(s) restored to stock.',
    )
    return redirect('order_detail', o_id=o_id)


@role_required('Gardener')
def gardener_orders(request):
    """Gardener fulfillment dashboard for incoming orders of their products."""
    status_filter = request.GET.get('status', '').strip()
    orders = (
        Order.objects.filter(p_id__g_id=request.actor)
        .select_related('c_id', 'p_id')
        .prefetch_related('payments')
        .order_by('-o_id')
    )
    if status_filter:
        orders = orders.filter(o_status=status_filter)

    return render(
        request,
        'order_app/gardener_orders.html',
        {
            'orders': orders,
            'status_filter': status_filter,
            'statuses': [s[0] for s in ORDER_STATUS_CHOICES],
        },
    )


@role_required('Gardener', 'Admin')
@require_POST
def update_order_status(request, o_id):
    """Update fulfillment status (Gardener for own orders, Admin for any order)."""
    order = get_object_or_404(Order.objects.select_related('p_id'), o_id=o_id)
    if request.actor_role == 'Gardener' and order.p_id.g_id_id != request.actor.g_id:
        messages.error(request, 'You can only update orders for your own products.')
        return redirect('gardener_orders')

    new_status = request.POST.get('o_status', '').strip()
    valid_statuses = [s[0] for s in ORDER_STATUS_CHOICES]
    if new_status not in valid_statuses:
        messages.error(request, 'Invalid order status.')
        return redirect('admin_orders' if request.actor_role == 'Admin' else 'gardener_orders')

    if request.actor_role == 'Gardener' and order.o_status == 'Cancelled':
        messages.error(request, 'Cancelled orders cannot be re-opened by Gardener.')
        return redirect('gardener_orders')

    with transaction.atomic():
        locked_order = Order.objects.select_for_update().get(o_id=order.o_id)
        was_cancelled = locked_order.o_status == 'Cancelled'
        if new_status == 'Cancelled' and not was_cancelled:
            Product.objects.filter(p_id=locked_order.p_id_id).update(
                p_stock=F('p_stock') + locked_order.o_quantity
            )
        locked_order.o_status = new_status
        locked_order.save(update_fields=['o_status'])

    messages.success(request, f'Order #{order.o_id} status updated to {new_status}.')
    return redirect(request.POST.get('next') or ('admin_orders' if request.actor_role == 'Admin' else 'gardener_orders'))


@role_required('Admin')
def admin_orders(request):
    """Admin system-wide order supervision, dispute resolution, and summary report."""
    status_filter = request.GET.get('status', '').strip()
    search = request.GET.get('q', '').strip()

    orders = Order.objects.select_related('c_id', 'p_id', 'p_id__g_id').prefetch_related('payments').order_by('-o_id')
    if status_filter:
        orders = orders.filter(o_status=status_filter)
    if search:
        orders = orders.filter(
            Q(o_track_no__icontains=search)
            | Q(c_id__c_name__icontains=search)
            | Q(p_id__p_name__icontains=search)
            | Q(p_id__g_id__g_business_name__icontains=search)
        )

    summary = (
        Order.objects.values('o_status')
        .annotate(count=Count('o_id'), revenue=Sum('o_total_amt'))
        .order_by('o_status')
    )
    total_revenue = Order.objects.exclude(o_status='Cancelled').aggregate(total=Sum('o_total_amt'))['total'] or Decimal('0.00')

    return render(
        request,
        'order_app/admin_orders.html',
        {
            'orders': orders,
            'status_filter': status_filter,
            'search': search,
            'statuses': [s[0] for s in ORDER_STATUS_CHOICES],
            'summary': summary,
            'total_revenue': total_revenue,
            'total_orders': Order.objects.count(),
        },
    )


@role_required('Admin')
def admin_orders_csv(request):
    """Export all orders as a CSV report."""
    response = HttpResponse(content_type='text/csv')
    response['Content-Disposition'] = 'attachment; filename="anvay_orders_report.csv"'
    writer = csv.writer(response)
    writer.writerow(['Order ID', 'Track No', 'Customer', 'Product', 'Nursery', 'Qty', 'Total', 'Status', 'Date'])
    for o in Order.objects.select_related('c_id', 'p_id', 'p_id__g_id').order_by('-o_id'):
        writer.writerow([
            o.o_id,
            o.o_track_no,
            o.c_id.c_name,
            o.p_id.p_name,
            o.p_id.g_id.g_business_name,
            o.o_quantity,
            o.o_total_amt,
            o.o_status,
            o.o_date,
        ])
    return response


def track_order_public(request):
    """Public courier tracker where anyone can search by ANV-XXXXXX tracking number."""
    track_no = request.GET.get('track_no', '').strip().upper()
    order = None
    searched = bool(track_no)
    invalid_format = False
    steps = ['Pending', 'Confirmed', 'Shipped', 'Delivered']
    current_step_idx = -1

    if track_no:
        if not TRACK_NO_RE.match(track_no):
            invalid_format = True
            messages.error(request, 'Tracking ID must follow format ANV-XXXXXX (e.g. ANV-1001AB).')
        else:
            order = (
                Order.objects.filter(o_track_no__iexact=track_no)
                .select_related('p_id', 'p_id__g_id')
                .first()
            )
            if order and order.o_status in steps:
                current_step_idx = steps.index(order.o_status)

    return render(
        request,
        'order_app/track_public.html',
        {
            'track_no': track_no,
            'order': order,
            'searched': searched,
            'invalid_format': invalid_format,
            'steps': steps,
            'current_step_idx': current_step_idx,
        },
    )
