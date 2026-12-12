import base64
from io import BytesIO
import secrets
import qrcode
from qrcode.image.pil import PilImage
import razorpay
from django.conf import settings
from .models import GatewayConfig

try:
    import truststore
    truststore.inject_into_ssl()
except Exception:
    pass

_PLACEHOLDER_MARKERS = ('your_key_id_here', 'your_key_secret_here', 'your_key', 'your_secret')


def _is_valid_key(val: str) -> bool:
    cleaned = (val or '').strip()
    if not cleaned:
        return False
    return not any(marker in cleaned.lower() for marker in _PLACEHOLDER_MARKERS)


def get_razorpay_credentials():
    """Return (key_id, key_secret) from Admin GatewayConfig or environment settings."""
    cfg = GatewayConfig.objects.order_by('-config_id').first()
    if cfg and _is_valid_key(cfg.razorpay_key_id) and _is_valid_key(cfg.razorpay_key_secret):
        return cfg.razorpay_key_id.strip(), cfg.razorpay_key_secret.strip()

    env_id = (getattr(settings, 'RAZORPAY_KEY_ID', '') or '').strip()
    env_secret = (getattr(settings, 'RAZORPAY_KEY_SECRET', '') or '').strip()
    if _is_valid_key(env_id) and _is_valid_key(env_secret):
        return env_id, env_secret

    return '', ''


def get_webhook_secret() -> str:
    """Return configured Razorpay webhook secret from GatewayConfig or environment."""
    cfg = GatewayConfig.objects.order_by('-config_id').first()
    if cfg and _is_valid_key(cfg.razorpay_webhook_secret):
        return cfg.razorpay_webhook_secret.strip()
    env_wh = (getattr(settings, 'RAZORPAY_WEBHOOK_SECRET', '') or '').strip()
    return env_wh if _is_valid_key(env_wh) else ''


def get_razorpay_client():
    """Return (razorpay.Client, key_id) when live/test keys are configured, else (None, '')."""
    key_id, key_secret = get_razorpay_credentials()
    if key_id and key_secret:
        client = razorpay.Client(auth=(key_id, key_secret))
        # Use OS/truststore SSL verification instead of Razorpay's outdated bundled ca-bundle.crt
        client.cert_path = True
        return client, key_id
    return None, ''


def create_gateway_order(amount_paise: int, receipt_ref: str, notes: dict | None = None) -> dict:
    """Create a Razorpay order via official SDK or simulated fallback when keys are unset."""
    client, key_id = get_razorpay_client()
    if client:
        order_payload = {
            'amount': amount_paise,
            'currency': 'INR',
            'receipt': receipt_ref,
            'payment_capture': 1,
        }
        if notes:
            order_payload['notes'] = {str(k): str(v)[:250] for k, v in notes.items()}
        data = client.order.create(order_payload)
        return {
            'simulated': False,
            'is_live_mode': key_id.startswith('rzp_live_'),
            'key_id': key_id,
            'razorpay_order_id': data['id'],
            'amount': data['amount'],
            'currency': data.get('currency', 'INR'),
        }

    return {
        'simulated': True,
        'is_live_mode': False,
        'key_id': 'rzp_test_anvay_sim',
        'razorpay_order_id': f'order_anv_{secrets.token_hex(6)}',
        'amount': amount_paise,
        'currency': 'INR',
    }


def create_payment_link(
    amount_paise: int,
    description: str,
    customer,
    callback_url: str,
    reference_id: str,
    notes: dict | None = None,
) -> dict:
    """Create a hosted Razorpay Payment Link (https://rzp.io/...) via official SDK."""
    client, _ = get_razorpay_client()
    if not client:
        raise ValueError('Razorpay API keys are not configured.')

    payload = {
        'amount': amount_paise,
        'currency': 'INR',
        'accept_partial': False,
        'reference_id': reference_id[:40],
        'description': description[:255],
        'customer': {
            'name': customer.c_name,
            'email': customer.c_email,
            'contact': customer.c_phone,
        },
        'notify': {'sms': False, 'email': False},
        'reminder_enable': False,
        'callback_url': callback_url,
        'callback_method': 'get',
    }
    if notes:
        payload['notes'] = {str(k): str(v)[:250] for k, v in notes.items()}
    return client.payment_link.create(payload)


def verify_payment_link_callback(params: dict) -> bool:
    """Verify Razorpay Payment Link GET callback signature."""
    client, _ = get_razorpay_client()
    if not client:
        return False
    try:
        return bool(
            client.utility.verify_payment_link_signature(
                {
                    'razorpay_payment_id': params.get('razorpay_payment_id', ''),
                    'payment_link_id': params.get('razorpay_payment_link_id', ''),
                    'payment_link_reference_id': params.get('razorpay_payment_link_reference_id', ''),
                    'payment_link_status': params.get('razorpay_payment_link_status', ''),
                    'razorpay_signature': params.get('razorpay_signature', ''),
                }
            )
        )
    except Exception:
        return False


def generate_upi_qr_data_uri(amount_rupees, order_ref: str) -> str:
    """Generate a UPI QR code PNG data URI (uses ANVAY_UPI_VPA if configured, else demo test QR)."""
    import os
    vpa = os.environ.get('ANVAY_UPI_VPA', '').strip() or 'success@razorpay'
    upi_uri = (
        f'upi://pay?pa={vpa}&pn=Anvay%20Nursery'
        f'&tr={order_ref}&am={amount_rupees:.2f}&cu=INR'
    )
    qr = qrcode.QRCode(version=1, box_size=5, border=2)
    qr.add_data(upi_uri)
    qr.make(fit=True)
    img = qr.make_image(image_factory=PilImage, fill_color='#1b4332', back_color='white')
    buf = BytesIO()
    img.save(buf, format='PNG')
    b64 = base64.b64encode(buf.getvalue()).decode('ascii')
    return f'data:image/png;base64,{b64}'
