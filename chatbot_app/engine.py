import re
from PIL import Image
from django.db.models import Q

from order_app.models import Order
from product_app.models import CATEGORY_CHOICES, Product

from .models import AIChatbot


def analyze_plant_image(image_file) -> str:
    """Inspect uploaded plant photo color distribution via Pillow to infer foliage health."""
    try:
        image_file.seek(0)
        img = Image.open(image_file).convert('RGB')
        img.thumbnail((160, 160))
        pixels = list(img.getdata())
        total = len(pixels) or 1

        green_px = 0
        yellow_px = 0
        brown_px = 0
        bright_sum = 0

        for r, g, b in pixels:
            bright_sum += (r + g + b) / 3.0
            if g > r + 15 and g > b + 15 and g > 55:
                green_px += 1
            elif r > 145 and g > 130 and b < 110 and abs(r - g) < 55:
                yellow_px += 1
            elif r > 90 and g < 95 and b < 75 and r > g:
                brown_px += 1

        green_pct = (green_px / total) * 100
        yellow_pct = (yellow_px / total) * 100
        brown_pct = (brown_px / total) * 100
        avg_bright = bright_sum / total

        findings = [
            f'Visual Leaf Scan: {green_pct:.0f}% healthy green tones, '
            f'{yellow_pct:.0f}% yellowing tones, {brown_pct:.0f}% dry/brown tones.'
        ]

        if yellow_pct >= 18:
            findings.append(
                'Care Advice: Notable leaf yellowing detected — check soil drainage to rule out overwatering, '
                'ensure bright indirect sunlight, and feed a balanced nitrogen-rich liquid fertilizer.'
            )
        elif brown_pct >= 20:
            findings.append(
                'Care Advice: Dry or brownish areas detected — trim dead tips cleanly, mist humidity-loving foliage, '
                'and move away from harsh midday sun or dry AC drafts.'
            )
        elif green_pct >= 25:
            findings.append(
                'Care Advice: Foliage looks vibrant and healthy! Water only when the top 2 inches of soil feel dry '
                'and wipe leaves gently to maximize photosynthesis.'
            )
        else:
            note = 'low-light image' if avg_bright < 75 else 'mixed background'
            findings.append(
                f'Care Advice: Detected {note}. For best leaf diagnostics, photograph foliage in natural daylight; '
                'maintain well-draining potting mix and moderate watering.'
            )
        return ' '.join(findings)
    except Exception:
        return (
            'Plant image uploaded! General tip: inspect leaf undersides for pests, ensure pot drainage holes are clear, '
            'and water only when the topsoil feels dry.'
        )


def _lookup_order_status(text: str, role: str, actor):
    """Look up live Order status when user asks about tracking or orders."""
    track_match = re.search(r'\b(ANV-[A-Z0-9]{4,10})\b', text.upper())
    if track_match:
        track_no = track_match.group(1)
        qs = Order.objects.filter(o_track_no__iexact=track_no).select_related('p_id')
        if role == 'Customer' and actor:
            qs = qs.filter(c_id=actor)
        order = qs.first()
        if order:
            return (
                f'Order #{order.o_id} ({order.o_track_no}) for "{order.p_id.p_name}" '
                f'is currently **{order.o_status}** (Total: Rs. {order.o_total_amt}).'
            )
        return f'No order found matching tracking number {track_no} under your account.'

    lower = text.lower()
    if any(k in lower for k in ('my order', 'order status', 'track', 'delivery', 'shipped', 'parcel')):
        if role == 'Customer' and actor:
            recent = Order.objects.filter(c_id=actor).select_related('p_id').order_by('-o_id')[:3]
            if not recent:
                return 'You have not placed any orders yet. Explore our approved catalog to get started!'
            lines = [
                f'#{o.o_id} ({o.o_track_no}): {o.p_id.p_name} x{o.o_quantity} — {o.o_status}'
                for o in recent
            ]
            return 'Your recent orders: ' + ' | '.join(lines)
        return 'Please sign in as a Customer or share your tracking code (e.g., ANV-XXXXXX) to check order status.'
    return None


def _lookup_product_stock(text: str):
    """Match approved catalog products or categories mentioned in the query."""
    lower = text.lower()
    wants_catalog = any(
        k in lower for k in ('stock', 'price', 'cost', 'available', 'buy', 'have', 'sell', 'catalog', 'plant', 'seed')
    )

    # Check category names
    for cat, _ in CATEGORY_CHOICES:
        if cat.lower() in lower and wants_catalog:
            matches = Product.objects.filter(is_approved=True, p_category=cat).order_by('-p_stock')[:3]
            if matches:
                items = [f'{p.p_name} (Rs. {p.p_price}, {p.p_stock} in stock)' for p in matches]
                return f'Top {cat} items in stock: ' + '; '.join(items) + '.'

    # Check direct product name overlap
    words = [w for w in re.findall(r'[a-zA-Z]{3,}', lower) if w not in {'the', 'for', 'with', 'plant', 'care', 'how', 'price', 'stock'}]
    if words:
        q_filter = Q()
        for w in words[:4]:
            q_filter |= Q(p_name__icontains=w)
        matched_products = Product.objects.filter(is_approved=True).filter(q_filter).order_by('-p_stock')[:3]
        if matched_products:
            items = [
                f'{p.p_name} [{p.p_category}] — Rs. {p.p_price} '
                f'({"In Stock: " + str(p.p_stock) if p.p_stock > 0 else "Out of Stock"}). Care: {p.p_description}'
                for p in matched_products
            ]
            return 'Catalog match: ' + ' | '.join(items)
    return None


def _match_chatbot_rule(text: str):
    """Score AIChatbot rules by matching comma-separated keywords in chat_rules."""
    lower = text.lower()
    tokens = set(re.findall(r'[a-z0-9]+', lower))
    best_rule = None
    best_score = 0

    for rule in AIChatbot.objects.all():
        keywords = [kw.strip().lower() for kw in rule.chat_rules.split(',') if kw.strip()]
        score = 0
        for kw in keywords:
            if kw in lower:
                score += 2 if ' ' in kw or kw in tokens else 1
        if score > best_score:
            best_score = score
            best_rule = rule

    return best_rule if best_score > 0 else None


def generate_chatbot_reply(user_message: str, uploaded_image=None, role: str = 'Guest', actor=None):
    """Run Anvay's hybrid Rule + Live DB + Plant Image analysis engine."""
    text = (user_message or '').strip()
    parts = []
    matched_rule = None

    if uploaded_image:
        parts.append(analyze_plant_image(uploaded_image))

    if text:
        order_reply = _lookup_order_status(text, role, actor)
        if order_reply:
            parts.append(order_reply)

        matched_rule = _match_chatbot_rule(text)
        if matched_rule:
            parts.append(f'{matched_rule.chat_response}')

        if not matched_rule and not order_reply:
            product_reply = _lookup_product_stock(text)
            if product_reply:
                parts.append(product_reply)
        elif any(k in text.lower() for k in ('price', 'stock', 'available', 'buy')):
            product_reply = _lookup_product_stock(text)
            if product_reply:
                parts.append(product_reply)

    if not parts:
        parts.append(
            "I'm Anvay's Botanical Assistant! Ask me about watering schedules, sunlight care, fertilizer, "
            "order tracking (e.g., 'track ANV-...'), plant stock/prices, returns, or upload a plant photo for leaf care advice."
        )

    return '\n\n'.join(parts), matched_rule
