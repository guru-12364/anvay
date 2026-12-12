import csv
import hashlib
import hmac
import json
import re
import secrets
from decimal import Decimal

import razorpay
from django.contrib import messages
from django.core import signing
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import F, Q, Sum
from django.http import HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.csrf import csrf_exempt, ensure_csrf_cookie
from django.views.decorators.http import require_POST, require_http_methods

from order_app.models import Order
from order_app.utils import build_cart_summary, generate_tracking_number
from product_app.models import Product
from profile_app.models import Customer
from profile_app.security import role_required
from profile_app.validators import RAZORPAY_KEY_RE, validate_upi_vpa

from .gateway import (
    create_gateway_order,
    create_payment_link,
    generate_upi_qr_data_uri,
    get_razorpay_client,
    get_razorpay_credentials,
    get_webhook_secret,
    verify_payment_link_callback,
)
from .models import PAYMENT_METHOD_CHOICES, GatewayConfig, Payment, PaymentTransactionMeta
from .pdf_utils import generate_invoice_pdf, generate_receipt_pdf


def _verify_razorpay_signature(order_id: str, payment_id: str, signature: str) -> bool:
    """Verify Razorpay payment signature using official Razorpay SDK utility."""
    client, _ = get_razorpay_client()
    if not client:
        return True
    try:
        client.utility.verify_payment_signature(
            {
                'razorpay_order_id': order_id,
                'razorpay_payment_id': payment_id,
                'razorpay_signature': signature,
            }
        )
        return True
    except razorpay.errors.SignatureVerificationError:
        return False


def _validate_simulated_method_detail(method: str, detail: str):
    """Validate simulated payment details (UPI VPA, card digits, or bank name); returns error str or None."""
    if method not in dict(PAYMENT_METHOD_CHOICES):
        return 'Invalid payment method selected.'
    if method == 'UPI':
        if not detail:
            return 'Please enter a valid UPI ID (e.g. success@razorpay).'
        vpa = detail[5:-1].strip() if detail.lower().startswith('upi (') and detail.endswith(')') else detail.strip()
        try:
            validate_upi_vpa(vpa)
        except ValidationError as exc:
            return exc.messages[0]
        return None
    if method == 'Card':
        if not detail or not re.search(r'\d{4}', detail):
            return 'Please enter valid card details (13-19 digits, MM/YY expiry, CVV).'
        return None
    if len(detail.strip()) < 3:
        return f'Please choose a valid {method} provider.'
    return None


def _resolve_razorpay_payment_details(rzp_payment_id: str, fallback_method: str, fallback_detail: str):
    """Fetch actual payment method & metadata from Razorpay SDK when live keys are active."""
    client, _ = get_razorpay_client()
    if not client or not rzp_payment_id:
        return fallback_method, fallback_detail

    method_map = {'upi': 'UPI', 'card': 'Card', 'netbanking': 'NetBanking', 'wallet': 'Wallet'}
    try:
        info = client.payment.fetch(rzp_payment_id)
        raw_method = (info.get('method') or '').lower()
        resolved_method = method_map.get(raw_method, fallback_method)
        detail = fallback_detail
        if raw_method == 'upi' and info.get('vpa'):
            detail = f"UPI ({info['vpa']})"
        elif raw_method == 'card' and isinstance(info.get('card'), dict):
            last4 = info['card'].get('last4', '')
            network = info['card'].get('network', 'Card')
            detail = f"{network} •••• {last4}".strip()
        elif raw_method == 'netbanking' and info.get('bank'):
            detail = f"Net Banking ({info['bank']})"
        elif raw_method == 'wallet':
            wallet_name = info.get('wallet') or 'MobiKwik'
            detail = f"Wallet ({wallet_name})"
        return resolved_method, detail[:80]
    except Exception:
        return fallback_method, fallback_detail


def _finalize_payment_atomic(
    request,
    customer,
    pay_method: str,
    method_detail: str,
    rzp_order_id: str,
    rzp_payment_id: str,
    rzp_signature: str,
    is_simulated: bool,
    existing_order_id=None,
    cart_override=None,
    skip_sig_verify: bool = False,
):
    """Shared atomic processor creating Order(s), Payment(s), and PaymentTransactionMeta idempotently."""
    if pay_method not in dict(PAYMENT_METHOD_CHOICES):
        pay_method = 'UPI'

    if not is_simulated and rzp_payment_id:
        existing_metas = list(
            PaymentTransactionMeta.objects.filter(razorpay_payment_id=rzp_payment_id).select_related('payment')
        )
        if existing_metas:
            existing_payments = [m.payment for m in existing_metas]
            redirect_url = (
                reverse('payment_verified_coin', args=[existing_payments[0].pay_id])
                if len(existing_payments) == 1
                else reverse('payment_verified_coin_multi')
            )
            return existing_payments, redirect_url

    if not is_simulated and not skip_sig_verify:
        if not _verify_razorpay_signature(rzp_order_id, rzp_payment_id, rzp_signature):
            raise ValueError('Payment signature verification failed.')
        pay_method, method_detail = _resolve_razorpay_payment_details(
            rzp_payment_id, pay_method, method_detail
        )

    if existing_order_id:
        with transaction.atomic():
            order = get_object_or_404(
                Order.objects.select_for_update(), o_id=existing_order_id, c_id=customer
            )
            if order.o_status == 'Cancelled':
                raise ValueError('Cannot pay for a cancelled order.')
            if order.payments.filter(pay_status='Paid').exists():
                raise ValueError('This order is already paid.')

            payment = Payment.objects.create(
                o_id=order,
                c_id=customer,
                pay_amount=order.o_total_amt,
                pay_method=pay_method,
                pay_status='Paid',
            )
            PaymentTransactionMeta.objects.create(
                payment=payment,
                razorpay_order_id=rzp_order_id,
                razorpay_payment_id=rzp_payment_id,
                method_detail=method_detail or f'{pay_method} Test Mode',
                receipt_no=f'REC-{payment.pay_id:05d}-{secrets.token_hex(2).upper()}',
                is_simulated=is_simulated,
            )
        return [payment], reverse('payment_verified_coin', args=[payment.pay_id])

    raw_cart = cart_override if cart_override is not None else (request.session.get('cart', {}) if request else {})
    if not raw_cart:
        raise ValueError('Your cart is empty.')

    created_payments = []
    with transaction.atomic():
        product_ids = [int(pid) for pid in raw_cart.keys() if str(pid).isdigit()]
        locked_products = {
            p.p_id: p
            for p in Product.objects.select_for_update().filter(p_id__in=product_ids, is_approved=True)
        }
        if not locked_products:
            raise ValueError('No valid approved products in cart.')

        for pid_str, qty in raw_cart.items():
            if not str(pid_str).isdigit():
                continue
            pid = int(pid_str)
            product = locked_products.get(pid)
            req_qty = int(qty)
            if not product or req_qty <= 0:
                continue
            if product.p_stock < req_qty:
                raise ValueError(f'Insufficient stock for {product.p_name} (available: {product.p_stock}).')

            line_total = (product.p_price * req_qty).quantize(Decimal('0.01'))
            Product.objects.filter(p_id=product.p_id).update(p_stock=F('p_stock') - req_qty)

            order = Order.objects.create(
                c_id=customer,
                p_id=product,
                o_quantity=req_qty,
                o_total_amt=line_total,
                o_status='Pending',
                o_track_no=generate_tracking_number(),
            )
            payment = Payment.objects.create(
                o_id=order,
                c_id=customer,
                pay_amount=line_total,
                pay_method=pay_method,
                pay_status='Paid',
            )
            PaymentTransactionMeta.objects.create(
                payment=payment,
                razorpay_order_id=rzp_order_id,
                razorpay_payment_id=rzp_payment_id,
                method_detail=method_detail or f'{pay_method} Checkout',
                receipt_no=f'REC-{payment.pay_id:05d}-{secrets.token_hex(2).upper()}',
                is_simulated=is_simulated,
            )
            created_payments.append(payment)

    if not created_payments:
        raise ValueError('No orders could be placed from your cart.')

    if request and hasattr(request, 'session'):
        request.session['cart'] = {}
        request.session.pop('preferred_pay_method', None)
        request.session.modified = True

    redirect_url = (
        reverse('payment_verified_coin', args=[created_payments[0].pay_id])
        if len(created_payments) == 1
        else reverse('payment_verified_coin_multi')
    )
    return created_payments, redirect_url


@role_required('Customer', json_response=True)
@require_POST
def create_razorpay_order(request):
    """Prepare a Razorpay (or interactive test-mode simulated) order for cart or existing order."""
    try:
        payload = json.loads(request.body.decode('utf-8') or '{}')
    except json.JSONDecodeError:
        payload = {}

    order_id = payload.get('order_id')
    if order_id:
        order = get_object_or_404(Order, o_id=order_id, c_id=request.actor)
        if order.o_status == 'Cancelled':
            return JsonResponse({'error': 'Cannot pay for a cancelled order.'}, status=400)
        amount_paise = int((order.o_total_amt * 100).quantize(Decimal('1')))
        receipt_ref = f'anv_ord_{order.o_id}'
        cart_data = {}
    else:
        items, grand_total = build_cart_summary(request)
        if not items:
            return JsonResponse({'error': 'Cart is empty or items are out of stock.'}, status=400)
        amount_paise = int((grand_total * 100).quantize(Decimal('1')))
        receipt_ref = f'anv_cart_{request.actor.c_id}_{secrets.token_hex(3)}'
        cart_data = request.session.get('cart', {})

    notes = {
        'c_id': str(request.actor.c_id),
        'order_id': str(order_id or ''),
        'cart': json.dumps(cart_data),
    }
    try:
        gateway_order = create_gateway_order(amount_paise, receipt_ref, notes=notes)
    except Exception as exc:
        return JsonResponse({'error': f'Razorpay gateway error: {exc}'}, status=502)

    ctx_token = signing.dumps(
        {
            'c_id': request.actor.c_id,
            'cart': cart_data,
            'order_id': order_id,
            'method': request.session.get('preferred_pay_method', 'UPI'),
        },
        salt='anvay-rzp-cb',
    )
    gateway_order['callback_url'] = f"{request.build_absolute_uri(reverse('razorpay_hosted_callback'))}?ctx={ctx_token}"
    return JsonResponse(gateway_order)


@role_required('Customer')
@ensure_csrf_cookie
def razorpay_gateway_page(request, o_id=None):
    """Dedicated Razorpay Hosted-style Payment Gateway Page supporting live & test checkout."""
    customer = request.actor
    if o_id is not None:
        order = get_object_or_404(Order.objects.select_related('p_id', 'p_id__g_id'), o_id=o_id, c_id=customer)
        if order.payments.filter(pay_status='Paid').exists():
            messages.info(request, f'Order #{order.o_id} is already paid.')
            return redirect('order_detail', o_id=order.o_id)
        if order.o_status == 'Cancelled':
            messages.error(request, 'Cannot pay for a cancelled order.')
            return redirect('order_detail', o_id=order.o_id)
        total_rupees = order.o_total_amt
        summary_label = f'Order #{order.o_id} ({order.p_id.p_name} x{order.o_quantity})'
        receipt_ref = f'anv_ord_{order.o_id}'
        items = [{'product': order.p_id, 'quantity': order.o_quantity, 'line_total': order.o_total_amt}]
    else:
        items, total_rupees = build_cart_summary(request)
        if not items:
            messages.warning(request, 'Your cart is empty.')
            return redirect('product_catalog')
        summary_label = f'Anvay Nursery Order ({len(items)} item(s))'
        receipt_ref = f'anv_cart_{customer.c_id}_{secrets.token_hex(3)}'

    selected_method = request.GET.get('method') or request.session.get('preferred_pay_method', 'UPI')
    if selected_method not in dict(PAYMENT_METHOD_CHOICES):
        selected_method = 'UPI'

    if request.method == 'POST':
        method = request.POST.get('pay_method', selected_method)
        method_detail = request.POST.get('method_detail', '').strip()[:80]
        rzp_order_id = request.POST.get('razorpay_order_id', '').strip()
        rzp_payment_id = (request.POST.get('razorpay_payment_id') or f'pay_sim_{secrets.token_hex(6)}').strip()
        rzp_signature = request.POST.get('razorpay_signature', '').strip()
        is_simulated = request.POST.get('is_simulated', 'true').lower() != 'false'

        if is_simulated:
            err = _validate_simulated_method_detail(method, method_detail)
            if err:
                messages.error(request, err)
                return redirect(f"{request.path}?method={method if method in dict(PAYMENT_METHOD_CHOICES) else 'UPI'}")

        try:
            _, redirect_url = _finalize_payment_atomic(
                request,
                customer,
                pay_method=method,
                method_detail=method_detail,
                rzp_order_id=rzp_order_id,
                rzp_payment_id=rzp_payment_id,
                rzp_signature=rzp_signature,
                is_simulated=is_simulated,
                existing_order_id=o_id,
            )
            messages.success(request, 'Payment authorized and order confirmed!')
            return redirect(redirect_url)
        except ValueError as exc:
            messages.error(request, str(exc))

    amount_paise = int((total_rupees * 100).quantize(Decimal('1')))
    gateway_error = ''
    force_sim = request.GET.get('sim') == '1'
    key_id, _ = get_razorpay_credentials()
    is_live_key = key_id.startswith('rzp_live_')

    order_notes = {
        'c_id': str(customer.c_id),
        'order_id': str(o_id or ''),
        'cart': json.dumps(request.session.get('cart', {}) if o_id is None else {}),
        'method': selected_method,
    }
    if force_sim and not is_live_key:
        gateway_order = {
            'simulated': True,
            'is_live_mode': False,
            'key_id': 'rzp_test_anvay_sim',
            'razorpay_order_id': f'order_anv_{secrets.token_hex(6)}',
            'amount': amount_paise,
            'currency': 'INR',
        }
    else:
        try:
            gateway_order = create_gateway_order(amount_paise, receipt_ref, notes=order_notes)
        except Exception as exc:
            gateway_error = str(exc)
            gateway_order = {
                'simulated': True,
                'is_live_mode': False,
                'key_id': 'rzp_test_anvay_sim',
                'razorpay_order_id': f'order_anv_{secrets.token_hex(6)}',
                'amount': amount_paise,
                'currency': 'INR',
            }

    upi_qr_uri = generate_upi_qr_data_uri(total_rupees, gateway_order['razorpay_order_id'])
    ctx_token = signing.dumps(
        {
            'c_id': customer.c_id,
            'cart': request.session.get('cart', {}) if o_id is None else {},
            'order_id': o_id,
            'method': selected_method,
        },
        salt='anvay-rzp-cb',
    )
    callback_url = f"{request.build_absolute_uri(reverse('razorpay_hosted_callback'))}?ctx={ctx_token}"

    import re
    prefill_contact = re.sub(r'\s+', '', customer.c_phone or '')
    manual_mode = request.GET.get('manual') == '1'
    cancel_url = f"{request.build_absolute_uri(request.path)}?method={selected_method}&manual=1"

    return render(
        request,
        'payment_app/razorpay_gateway.html',
        {
            'customer': customer,
            'prefill_contact': prefill_contact,
            'order_id': o_id,
            'items': items,
            'total_rupees': total_rupees,
            'summary_label': summary_label,
            'selected_method': selected_method,
            'gateway_order': gateway_order,
            'gateway_error': gateway_error,
            'upi_qr_uri': upi_qr_uri,
            'callback_url': callback_url,
            'cancel_url': cancel_url,
            'auto_redirect_hosted': (not gateway_order['simulated']) and (not manual_mode),
        },
    )


@role_required('Customer')
def razorpay_payment_link_redirect(request, o_id=None):
    """Create a hosted Razorpay Payment Link (rzp.io) and redirect the browser straight to it."""
    customer = request.actor
    if o_id is not None:
        order = get_object_or_404(Order.objects.select_related('p_id'), o_id=o_id, c_id=customer)
        if order.o_status == 'Cancelled' or order.payments.filter(pay_status='Paid').exists():
            messages.error(request, 'Order cannot be paid via payment link.')
            return redirect('order_detail', o_id=o_id)
        total_rupees = order.o_total_amt
        description = f'Anvay Order #{order.o_id} - {order.p_id.p_name}'
        cart_data = {}
    else:
        items, total_rupees = build_cart_summary(request)
        if not items:
            messages.warning(request, 'Your cart is empty.')
            return redirect('product_catalog')
        description = f'Anvay Nursery Order ({len(items)} item(s))'
        cart_data = request.session.get('cart', {})

    amount_paise = int((total_rupees * 100).quantize(Decimal('1')))
    ref_id = f'anv_{customer.c_id}_{secrets.token_hex(4)}'
    ctx_token = signing.dumps(
        {
            'c_id': customer.c_id,
            'cart': cart_data,
            'order_id': o_id,
            'method': request.session.get('preferred_pay_method', 'UPI'),
        },
        salt='anvay-rzp-plink',
    )
    cb_url = f"{request.build_absolute_uri(reverse('razorpay_payment_link_callback'))}?ctx={ctx_token}"

    try:
        plink = create_payment_link(
            amount_paise=amount_paise,
            description=description,
            customer=customer,
            callback_url=cb_url,
            reference_id=ref_id,
            notes={'c_id': str(customer.c_id), 'order_id': str(o_id or ''), 'cart': json.dumps(cart_data)},
        )
        short_url = plink.get('short_url')
        if not short_url:
            raise ValueError('Razorpay did not return a payment link URL.')
        return redirect(short_url)
    except Exception as exc:
        messages.error(request, f'Could not create Razorpay Payment Link: {exc}')
        return redirect('razorpay_gateway_order', o_id=o_id) if o_id else redirect('razorpay_gateway')


def razorpay_payment_link_callback(request):
    """Handle GET callback when customer completes payment on Razorpay Payment Link (rzp.io)."""
    from profile_app.security import get_current_actor, login_actor

    ctx_token = request.GET.get('ctx', '').strip()
    role, customer = get_current_actor(request)
    existing_order_id = None
    cart_override = None
    preferred_method = 'UPI'

    if ctx_token:
        try:
            ctx = signing.loads(ctx_token, salt='anvay-rzp-plink', max_age=3600)
            if not customer:
                customer = Customer.objects.filter(c_id=ctx.get('c_id')).first()
                role = 'Customer' if customer else None
            existing_order_id = ctx.get('order_id')
            cart_override = ctx.get('cart') or None
            preferred_method = ctx.get('method', 'UPI')
        except signing.BadSignature:
            pass

    if role != 'Customer' or not customer:
        messages.error(request, 'Invalid or expired payment link session.')
        return redirect('login_role', role='Customer')

    status = request.GET.get('razorpay_payment_link_status', '').lower()
    rzp_payment_id = request.GET.get('razorpay_payment_id', '').strip()
    plink_id = request.GET.get('razorpay_payment_link_id', '').strip()

    if status != 'paid' or not rzp_payment_id:
        messages.error(request, f'Payment Link was not completed (status: {status or "cancelled"}).')
        return redirect('checkout')

    if not verify_payment_link_callback(request.GET):
        messages.error(request, 'Razorpay Payment Link signature verification failed.')
        return redirect('checkout')

    try:
        _, redirect_url = _finalize_payment_atomic(
            request,
            customer,
            pay_method=preferred_method,
            method_detail=f'Razorpay Link ({plink_id})',
            rzp_order_id=plink_id,
            rzp_payment_id=rzp_payment_id,
            rzp_signature='',
            is_simulated=False,
            existing_order_id=int(existing_order_id) if str(existing_order_id).isdigit() else None,
            cart_override=cart_override,
            skip_sig_verify=True,
        )
        login_actor(request, 'Customer', customer)
        messages.success(request, 'Razorpay Payment Link verified and order confirmed!')
        return redirect(redirect_url)
    except ValueError as exc:
        messages.error(request, str(exc))
        return redirect('checkout')


@csrf_exempt
@require_http_methods(['GET', 'POST'])
def razorpay_hosted_callback(request):
    """Handle redirect GET/POST callback from Razorpay Hosted / Standard Checkout."""
    from profile_app.models import Customer
    from profile_app.security import get_current_actor, login_actor

    params = request.POST if request.method == 'POST' else request.GET
    rzp_order_id = params.get('razorpay_order_id', '').strip()
    rzp_payment_id = params.get('razorpay_payment_id', '').strip()
    rzp_signature = params.get('razorpay_signature', '').strip()
    err_desc = params.get('error[description]', '').strip()

    role, customer = get_current_actor(request)
    existing_order_id = request.GET.get('order_id') or params.get('order_id') or None
    cart_override = None
    preferred_method = 'UPI'

    ctx_token = request.GET.get('ctx', '').strip()
    if ctx_token:
        try:
            ctx = signing.loads(ctx_token, salt='anvay-rzp-cb', max_age=3600)
            if not customer:
                customer = Customer.objects.filter(c_id=ctx.get('c_id')).first()
                role = 'Customer' if customer else None
            if not existing_order_id and ctx.get('order_id'):
                existing_order_id = ctx.get('order_id')
            if ctx.get('cart'):
                cart_override = ctx['cart']
                if not request.session.get('cart'):
                    request.session['cart'] = ctx['cart']
            preferred_method = ctx.get('method', 'UPI')
        except signing.BadSignature:
            pass

    if role != 'Customer' or not customer:
        messages.error(request, 'Session expired during Razorpay redirect. Please sign in.')
        return redirect('login_role', role='Customer')

    if err_desc:
        messages.error(request, f'Razorpay payment failed: {err_desc}')
        return redirect('checkout')

    if not rzp_payment_id or not rzp_order_id:
        messages.error(request, 'Razorpay payment was cancelled or incomplete.')
        return redirect('checkout')

    try:
        _, redirect_url = _finalize_payment_atomic(
            request,
            customer,
            pay_method=preferred_method,
            method_detail='Razorpay Checkout',
            rzp_order_id=rzp_order_id,
            rzp_payment_id=rzp_payment_id,
            rzp_signature=rzp_signature,
            is_simulated=False,
            existing_order_id=int(existing_order_id) if str(existing_order_id).isdigit() else None,
            cart_override=cart_override,
        )
        login_actor(request, 'Customer', customer)
        messages.success(request, 'Razorpay payment verified successfully!')
        return redirect(redirect_url)
    except ValueError as exc:
        messages.error(request, str(exc))
        return redirect('checkout')


@role_required('Customer', json_response=True)
@require_POST
def complete_checkout_payment(request):
    """JSON endpoint finalizing Razorpay / simulated payment, Order(s), and Payment(s)."""
    try:
        data = json.loads(request.body.decode('utf-8') or '{}')
    except json.JSONDecodeError:
        return JsonResponse({'error': 'Invalid JSON payload.'}, status=400)

    pay_method = data.get('pay_method', 'UPI')
    method_detail = (data.get('method_detail') or '').strip()[:80]
    is_simulated = bool(data.get('is_simulated', True))
    if is_simulated:
        err = _validate_simulated_method_detail(pay_method, method_detail)
        if err:
            return JsonResponse({'error': err}, status=400)

    try:
        created_payments, redirect_url = _finalize_payment_atomic(
            request,
            request.actor,
            pay_method=pay_method,
            method_detail=method_detail,
            rzp_order_id=(data.get('razorpay_order_id') or '').strip(),
            rzp_payment_id=(data.get('razorpay_payment_id') or f'pay_anv_{secrets.token_hex(6)}').strip(),
            rzp_signature=(data.get('razorpay_signature') or '').strip(),
            is_simulated=is_simulated,
            existing_order_id=data.get('order_id'),
        )
    except ValueError as exc:
        return JsonResponse({'error': str(exc)}, status=400)

    return JsonResponse(
        {
            'success': True,
            'order_count': len(created_payments),
            'redirect_url': redirect_url,
        }
    )


@csrf_exempt
@require_POST
def razorpay_webhook(request):
    """Handle asynchronous server-to-server Razorpay webhooks (payment.captured, refund.processed)."""
    webhook_secret = get_webhook_secret()
    if not webhook_secret:
        return JsonResponse({'error': 'Webhook secret not configured.'}, status=400)

    raw_body = request.body or b''
    signature = request.META.get('HTTP_X_RAZORPAY_SIGNATURE', '').strip()
    expected = hmac.new(webhook_secret.encode('utf-8'), raw_body, hashlib.sha256).hexdigest()
    if not signature or not hmac.compare_digest(expected, signature):
        return JsonResponse({'error': 'Invalid webhook signature.'}, status=400)

    try:
        event_data = json.loads(raw_body.decode('utf-8') or '{}')
    except json.JSONDecodeError:
        return JsonResponse({'error': 'Invalid JSON body.'}, status=400)

    event = event_data.get('event', '')
    payload = event_data.get('payload', {})

    if event == 'payment.captured':
        pay_entity = (payload.get('payment') or {}).get('entity') or {}
        rzp_payment_id = (pay_entity.get('id') or '').strip()
        rzp_order_id = (pay_entity.get('order_id') or '').strip()
        if not rzp_payment_id:
            return JsonResponse({'status': 'ignored', 'reason': 'missing payment id'})

        if PaymentTransactionMeta.objects.filter(razorpay_payment_id=rzp_payment_id).exists():
            return JsonResponse({'status': 'already_processed', 'event': event})

        notes = pay_entity.get('notes') or {}
        if not notes and rzp_order_id:
            client, _ = get_razorpay_client()
            if client:
                try:
                    notes = client.order.fetch(rzp_order_id).get('notes') or {}
                except Exception:
                    notes = {}

        c_id = notes.get('c_id')
        customer = Customer.objects.filter(c_id=c_id).first() if str(c_id).isdigit() else None
        if not customer:
            return JsonResponse({'status': 'ignored', 'reason': 'customer not in order notes'})

        method_map = {'upi': 'UPI', 'card': 'Card', 'netbanking': 'NetBanking', 'wallet': 'Wallet'}
        raw_method = (pay_entity.get('method') or '').lower()
        pay_method = method_map.get(raw_method, notes.get('method', 'UPI'))
        detail = f'Razorpay Webhook ({raw_method or pay_method})'

        existing_order_id = notes.get('order_id') or None
        cart_override = None
        if not existing_order_id and notes.get('cart'):
            try:
                cart_override = json.loads(notes['cart'])
            except json.JSONDecodeError:
                cart_override = None

        try:
            _finalize_payment_atomic(
                None,
                customer,
                pay_method=pay_method,
                method_detail=detail[:80],
                rzp_order_id=rzp_order_id,
                rzp_payment_id=rzp_payment_id,
                rzp_signature='',
                is_simulated=False,
                existing_order_id=int(existing_order_id) if str(existing_order_id).isdigit() else None,
                cart_override=cart_override,
                skip_sig_verify=True,
            )
        except ValueError as exc:
            return JsonResponse({'status': 'skipped', 'reason': str(exc)})

        return JsonResponse({'status': 'processed', 'event': event})

    if event == 'refund.processed':
        refund_entity = (payload.get('refund') or {}).get('entity') or {}
        rzp_payment_id = (refund_entity.get('payment_id') or '').strip()
        if rzp_payment_id:
            with transaction.atomic():
                metas = PaymentTransactionMeta.objects.filter(
                    razorpay_payment_id=rzp_payment_id
                ).select_related('payment', 'payment__o_id')
                for meta in metas:
                    pay = Payment.objects.select_for_update().get(pay_id=meta.payment_id)
                    if pay.pay_status != 'Refunded':
                        ord_obj = Order.objects.select_for_update().get(o_id=pay.o_id_id)
                        if ord_obj.o_status != 'Cancelled':
                            Product.objects.filter(p_id=ord_obj.p_id_id).update(
                                p_stock=F('p_stock') + ord_obj.o_quantity
                            )
                            ord_obj.o_status = 'Cancelled'
                            ord_obj.save(update_fields=['o_status'])
                        pay.pay_status = 'Refunded'
                        pay.save(update_fields=['pay_status'])
        return JsonResponse({'status': 'processed', 'event': event})

    return JsonResponse({'status': 'ignored', 'event': event})


@role_required('Customer')
@ensure_csrf_cookie
def pay_existing_order(request, o_id):
    """Redirect unpaid existing order directly to the Razorpay Gateway page."""
    order = get_object_or_404(Order, o_id=o_id, c_id=request.actor)
    if order.payments.filter(pay_status='Paid').exists():
        messages.info(request, f'Order #{order.o_id} is already paid.')
        return redirect('order_detail', o_id=order.o_id)
    if order.o_status == 'Cancelled':
        messages.error(request, 'Cannot pay for a cancelled order.')
        return redirect('order_detail', o_id=order.o_id)
    return redirect('razorpay_gateway_order', o_id=order.o_id)


@role_required('Customer')
def customer_payments(request):
    """Customer payment history and downloadable receipt links."""
    payments = (
        Payment.objects.filter(c_id=request.actor)
        .select_related('o_id', 'o_id__p_id', 'meta')
        .order_by('-pay_id')
    )
    if request.GET.get('placed') == '1':
        messages.success(request, 'Your orders and payments have been confirmed! View receipts below.')

    return render(request, 'payment_app/customer_payments.html', {'payments': payments})


@role_required('Gardener')
def gardener_payments(request):
    """Gardener payment history for orders of their products."""
    payments = (
        Payment.objects.filter(o_id__p_id__g_id=request.actor)
        .select_related('o_id', 'o_id__p_id', 'c_id', 'meta')
        .order_by('-pay_id')
    )
    total_paid = payments.filter(pay_status='Paid').aggregate(total=Sum('pay_amount'))['total'] or Decimal('0.00')
    total_refunded = payments.filter(pay_status='Refunded').aggregate(total=Sum('pay_amount'))['total'] or Decimal('0.00')

    return render(
        request,
        'payment_app/gardener_payments.html',
        {
            'payments': payments,
            'total_paid': total_paid,
            'total_refunded': total_refunded,
        },
    )


@role_required('Admin')
def admin_payments(request):
    """Admin transactions ledger, refund execution, invoices, and payment reports."""
    status_filter = request.GET.get('status', '').strip()
    method_filter = request.GET.get('method', '').strip()
    search = request.GET.get('q', '').strip()

    payments = (
        Payment.objects.select_related('o_id', 'o_id__p_id', 'o_id__p_id__g_id', 'c_id', 'meta')
        .order_by('-pay_id')
    )
    if status_filter:
        payments = payments.filter(pay_status=status_filter)
    if method_filter:
        payments = payments.filter(pay_method=method_filter)
    if search:
        payments = payments.filter(
            Q(c_id__c_name__icontains=search)
            | Q(o_id__o_track_no__icontains=search)
            | Q(o_id__p_id__p_name__icontains=search)
        )

    total_paid = Payment.objects.filter(pay_status='Paid').aggregate(total=Sum('pay_amount'))['total'] or Decimal('0.00')
    total_refunded = Payment.objects.filter(pay_status='Refunded').aggregate(total=Sum('pay_amount'))['total'] or Decimal('0.00')

    return render(
        request,
        'payment_app/admin_payments.html',
        {
            'payments': payments,
            'status_filter': status_filter,
            'method_filter': method_filter,
            'search': search,
            'methods': [m[0] for m in PAYMENT_METHOD_CHOICES],
            'total_paid': total_paid,
            'total_refunded': total_refunded,
        },
    )


@role_required('Admin')
def admin_payments_csv(request):
    """Export all payment transactions as a CSV report."""
    response = HttpResponse(content_type='text/csv')
    response['Content-Disposition'] = 'attachment; filename="anvay_payments_report.csv"'
    writer = csv.writer(response)
    writer.writerow(['Pay ID', 'Order ID', 'Track No', 'Customer', 'Product', 'Method', 'Amount', 'Status', 'Date'])
    for p in Payment.objects.select_related('o_id', 'o_id__p_id', 'c_id').order_by('-pay_id'):
        writer.writerow([
            p.pay_id,
            p.o_id_id,
            p.o_id.o_track_no,
            p.c_id.c_name,
            p.o_id.p_id.p_name,
            p.pay_method,
            p.pay_amount,
            p.pay_status,
            p.pay_date,
        ])
    return response


@role_required('Admin')
def admin_gateway_settings(request):
    """Allow Admin to configure or test Razorpay Test Mode API credentials from UI."""
    cfg = GatewayConfig.objects.order_by('-config_id').first()
    if request.method == 'POST':
        action = request.POST.get('action', 'save')
        if action == 'clear':
            GatewayConfig.objects.all().delete()
            messages.info(request, 'Cleared stored Razorpay keys. Interactive Test Simulator is active.')
            return redirect('admin_gateway_settings')

        key_id = request.POST.get('razorpay_key_id', '').strip()
        key_secret = request.POST.get('razorpay_key_secret', '').strip()
        webhook_secret = request.POST.get('razorpay_webhook_secret', '').strip()

        if not RAZORPAY_KEY_RE.match(key_id):
            messages.error(request, 'Razorpay Key ID must start with "rzp_test_" or "rzp_live_" followed by alphanumeric characters.')
            return redirect('admin_gateway_settings')
        if len(key_secret) < 6 or len(key_secret) > 120 or ' ' in key_secret:
            messages.error(request, 'Razorpay Key Secret must be 6-120 characters with no spaces.')
            return redirect('admin_gateway_settings')
        if webhook_secret and (len(webhook_secret) < 6 or len(webhook_secret) > 120 or ' ' in webhook_secret):
            messages.error(request, 'Webhook Secret must be 6-120 characters with no spaces.')
            return redirect('admin_gateway_settings')

        if not cfg:
            cfg = GatewayConfig()
        cfg.razorpay_key_id = key_id
        cfg.razorpay_key_secret = key_secret
        cfg.razorpay_webhook_secret = webhook_secret
        cfg.save()
        if action == 'test':
            client, _ = get_razorpay_client()
            if not client:
                messages.warning(request, 'Please enter valid Razorpay Test Mode keys (not placeholder text).')
            else:
                try:
                    client.order.all({'count': 1})
                    messages.success(request, 'Razorpay API connection verified successfully!')
                except Exception as exc:
                    messages.error(request, f'Razorpay verification failed: {exc}')
        else:
            messages.success(request, 'Razorpay gateway configuration saved.')
        return redirect('admin_gateway_settings')

    active_key_id, active_secret = get_razorpay_credentials()
    webhook_url = request.build_absolute_uri(reverse('razorpay_webhook'))
    return render(
        request,
        'payment_app/gateway_settings.html',
        {
            'cfg': cfg,
            'active_key_id': active_key_id,
            'has_live_keys': bool(active_key_id and active_secret),
            'webhook_url': webhook_url,
        },
    )


@role_required('Admin')
@require_POST
def admin_refund_payment(request, pay_id):
    """Admin initiates refund: calls Razorpay Refund API for live payments, marks Refunded & Cancelled, restores stock."""
    client, _ = get_razorpay_client()
    with transaction.atomic():
        payment = get_object_or_404(
            Payment.objects.select_for_update().select_related('o_id', 'meta'), pay_id=pay_id
        )
        if payment.pay_status == 'Refunded':
            messages.info(request, f'Payment #{payment.pay_id} is already refunded.')
            return redirect('admin_payments')

        meta = getattr(payment, 'meta', None)
        if client and meta and not meta.is_simulated and meta.razorpay_payment_id:
            try:
                amount_paise = int((payment.pay_amount * 100).quantize(Decimal('1')))
                client.payment.refund(meta.razorpay_payment_id, {'amount': amount_paise})
            except Exception as exc:
                messages.error(request, f'Razorpay refund failed: {exc}')
                return redirect('admin_payments')

        order = Order.objects.select_for_update().get(o_id=payment.o_id_id)
        if order.o_status != 'Cancelled':
            Product.objects.filter(p_id=order.p_id_id).update(p_stock=F('p_stock') + order.o_quantity)
            order.o_status = 'Cancelled'
            order.save(update_fields=['o_status'])

        payment.pay_status = 'Refunded'
        payment.save(update_fields=['pay_status'])

    messages.success(
        request,
        f'Refund processed for Payment #{payment.pay_id} (Order #{order.o_id} marked Cancelled).',
    )
    return redirect('admin_payments')


def _authorize_payment_doc(request, payment):
    role = request.actor_role
    actor = request.actor
    if role == 'Customer' and payment.c_id_id != actor.c_id:
        return False
    if role == 'Gardener' and payment.o_id.p_id.g_id_id != actor.g_id:
        return False
    return True


def _authorize_order_doc(request, order):
    role = request.actor_role
    actor = request.actor
    if role == 'Customer' and order.c_id_id != actor.c_id:
        return False
    if role == 'Gardener' and order.p_id.g_id_id != actor.g_id:
        return False
    return True


@role_required('Customer')
def payment_verified_coin_page(request, pay_id=None):
    """Post-callback celebratory 3D Rolling Coin page redirecting to the Payment Receipt in 3 seconds."""
    payment = None
    if pay_id is not None:
        payment = get_object_or_404(
            Payment.objects.select_related('o_id', 'o_id__p_id', 'c_id', 'meta'),
            pay_id=pay_id,
            c_id=request.actor,
        )
        target_url = reverse('payment_receipt_html', args=[payment.pay_id])
        target_label = 'Payment Receipt'
    else:
        target_url = f"{reverse('customer_payments')}?placed=1"
        target_label = 'Payments History'

    return render(
        request,
        'payment_app/payment_verified_coin.html',
        {
            'payment': payment,
            'target_url': target_url,
            'target_label': target_label,
        },
    )


@role_required('Customer', 'Gardener', 'Admin')
def payment_receipt_html(request, pay_id):
    """Printable HTML Payment Receipt."""
    payment = get_object_or_404(
        Payment.objects.select_related('o_id', 'o_id__p_id', 'o_id__p_id__g_id', 'c_id', 'meta'),
        pay_id=pay_id,
    )
    if not _authorize_payment_doc(request, payment):
        messages.error(request, 'Access denied for this receipt.')
        return redirect('dashboard')
    return render(request, 'payment_app/receipt.html', {'payment': payment})


@role_required('Customer', 'Gardener', 'Admin')
def payment_receipt_pdf(request, pay_id):
    """Downloadable PDF Payment Receipt."""
    payment = get_object_or_404(
        Payment.objects.select_related('o_id', 'o_id__p_id', 'o_id__p_id__g_id', 'c_id', 'meta'),
        pay_id=pay_id,
    )
    if not _authorize_payment_doc(request, payment):
        messages.error(request, 'Access denied for this receipt.')
        return redirect('dashboard')

    pdf_buffer = generate_receipt_pdf(payment)
    response = HttpResponse(pdf_buffer.getvalue(), content_type='application/pdf')
    response['Content-Disposition'] = f'attachment; filename="Anvay_Receipt_{payment.pay_id}.pdf"'
    return response


@role_required('Customer', 'Gardener', 'Admin')
def order_invoice_html(request, o_id):
    """Printable HTML Official Tax Invoice."""
    order = get_object_or_404(
        Order.objects.select_related('c_id', 'p_id', 'p_id__g_id').prefetch_related('payments', 'payments__meta'),
        o_id=o_id,
    )
    if not _authorize_order_doc(request, order):
        messages.error(request, 'Access denied for this invoice.')
        return redirect('dashboard')
    payment = order.payments.order_by('-pay_id').first()
    return render(request, 'payment_app/invoice.html', {'order': order, 'payment': payment})


@role_required('Customer', 'Gardener', 'Admin')
def order_invoice_pdf(request, o_id):
    """Downloadable PDF Official Tax Invoice."""
    order = get_object_or_404(
        Order.objects.select_related('c_id', 'p_id', 'p_id__g_id').prefetch_related('payments', 'payments__meta'),
        o_id=o_id,
    )
    if not _authorize_order_doc(request, order):
        messages.error(request, 'Access denied for this invoice.')
        return redirect('dashboard')

    pdf_buffer = generate_invoice_pdf(order)
    response = HttpResponse(pdf_buffer.getvalue(), content_type='application/pdf')
    response['Content-Disposition'] = f'attachment; filename="Anvay_Invoice_{order.o_id}.pdf"'
    return response
