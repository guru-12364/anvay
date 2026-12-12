import secrets
import string
from decimal import Decimal
from product_app.models import Product
from .models import Order


def generate_tracking_number() -> str:
    """Generate a unique courier tracking number formatted as ANV-XXXXXX."""
    alphabet = string.ascii_uppercase + string.digits
    while True:
        code = ''.join(secrets.choice(alphabet) for _ in range(6))
        track_no = f'ANV-{code}'
        if not Order.objects.filter(o_track_no=track_no).exists():
            return track_no


def build_cart_summary(request):
    """Resolve session cart dictionary into validated Product line items and total."""
    raw_cart = request.session.get('cart', {})
    if not isinstance(raw_cart, dict):
        raw_cart = {}

    items = []
    grand_total = Decimal('0.00')
    cleaned_cart = {}

    product_ids = [int(pid) for pid in raw_cart.keys() if str(pid).isdigit()]
    products_by_id = {
        p.p_id: p
        for p in Product.objects.filter(p_id__in=product_ids, is_approved=True).select_related('g_id')
    }

    for pid_str, qty in raw_cart.items():
        if not str(pid_str).isdigit():
            continue
        pid = int(pid_str)
        product = products_by_id.get(pid)
        if not product or product.p_stock <= 0:
            continue
        safe_qty = max(1, min(int(qty), product.p_stock))
        cleaned_cart[str(pid)] = safe_qty
        line_total = (product.p_price * safe_qty).quantize(Decimal('0.01'))
        grand_total += line_total
        items.append(
            {
                'product': product,
                'quantity': safe_qty,
                'line_total': line_total,
            }
        )

    if cleaned_cart != raw_cart:
        request.session['cart'] = cleaned_cart
        request.session.modified = True

    return items, grand_total
