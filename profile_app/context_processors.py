from .security import get_current_actor
from payment_app.gateway import get_razorpay_credentials
from product_app.models import Product


def anvay_context(request):
    """Provide current actor, cart count, and platform metadata to all templates."""
    role, actor = get_current_actor(request)
    cart = request.session.get('cart', {})
    cart_count = sum(int(qty) for qty in cart.values()) if isinstance(cart, dict) else 0
    pending_approvals_count = 0
    if role == 'Admin':
        pending_approvals_count = Product.objects.filter(is_approved=False).count()
    key_id, key_secret = get_razorpay_credentials()
    return {
        'current_role': role,
        'current_user': actor,
        'cart_count': cart_count,
        'pending_approvals_count': pending_approvals_count,
        'razorpay_configured': bool(key_id and key_secret),
    }
