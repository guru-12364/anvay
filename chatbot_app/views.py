import re
from django.contrib import messages
from django.core.exceptions import ValidationError
from django.db.models import Q
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.csrf import ensure_csrf_cookie
from django.views.decorators.http import require_POST

from product_app.models import Product
from profile_app.security import get_current_actor, role_required
from profile_app.validators import validate_uploaded_image

from .engine import generate_chatbot_reply
from .forms import AIChatbotRuleForm
from .models import AIChatbot, ChatHistory


@ensure_csrf_cookie
def chatbot_page(request):
    """Interactive AI Chatbot page with quick topic chips and plant image upload."""
    role, actor = get_current_actor(request)
    if role == 'Customer' and actor:
        histories = ChatHistory.objects.filter(c_id=actor).order_by('-history_id')[:20]
    elif actor:
        histories = ChatHistory.objects.filter(
            user_role=role, user_name=request.session.get('anvay_name', '')
        ).order_by('-history_id')[:20]
    else:
        histories = ChatHistory.objects.none()

    quick_topics = AIChatbot.objects.all().order_by('chat_id')[:8]
    return render(
        request,
        'chatbot_app/chatbot.html',
        {
            'histories': list(reversed(list(histories))),
            'quick_topics': quick_topics,
        },
    )


@require_POST
def chatbot_ask(request):
    """AJAX/JSON endpoint handling text queries and plant image uploads."""
    role, actor = get_current_actor(request)
    user_message = request.POST.get('message', '').strip()
    uploaded_image = request.FILES.get('image')

    if not user_message and not uploaded_image:
        return JsonResponse({'error': 'Please enter a message or upload a plant photo.'}, status=400)
    if len(user_message) > 500:
        return JsonResponse({'error': 'Message must be 500 characters or fewer.'}, status=400)
    if uploaded_image:
        try:
            validate_uploaded_image(uploaded_image, max_mb=5)
        except ValidationError as exc:
            return JsonResponse({'error': exc.messages[0]}, status=400)

    reply, matched_rule = generate_chatbot_reply(
        user_message, uploaded_image=uploaded_image, role=role or 'Guest', actor=actor
    )

    if uploaded_image:
        uploaded_image.seek(0)

    history = ChatHistory.objects.create(
        c_id=actor if role == 'Customer' else None,
        user_role=role or 'Guest',
        user_name=request.session.get('anvay_name', 'Guest')[:25],
        user_message=user_message or '[Uploaded Plant Image]',
        uploaded_image=uploaded_image,
        bot_response=reply,
        matched_rule=matched_rule,
    )

    suggestions = []
    if user_message:
        words = [w for w in re.findall(r'[a-zA-Z]{3,}', user_message.lower()) if w not in {'the', 'for', 'with', 'plant', 'care', 'how', 'price', 'stock', 'order', 'track'}]
        if words:
            q_filter = Q()
            for w in words[:3]:
                q_filter |= Q(p_name__icontains=w) | Q(p_category__icontains=w)
            for p in Product.objects.filter(is_approved=True).filter(q_filter).order_by('-p_stock')[:3]:
                suggestions.append({
                    'name': p.p_name,
                    'price': str(p.p_price),
                    'stock': p.p_stock,
                    'url': reverse('product_detail', args=[p.p_id]),
                })

    return JsonResponse(
        {
            'reply': reply,
            'image_url': history.uploaded_image.url if history.uploaded_image else '',
            'matched_question': matched_rule.chat_question if matched_rule else '',
            'suggestions': suggestions,
            'timestamp': history.created_at.strftime('%H:%M'),
        }
    )


@role_required('Admin')
def admin_chatbot_manage(request):
    """Admin CRUD for AIChatbot knowledge base rules and ChatHistory logs."""
    edit_id = request.GET.get('edit')
    edit_instance = get_object_or_404(AIChatbot, chat_id=edit_id) if edit_id and edit_id.isdigit() else None

    if request.method == 'POST':
        target_id = request.POST.get('chat_id')
        instance = get_object_or_404(AIChatbot, chat_id=target_id) if target_id else None
        form = AIChatbotRuleForm(request.POST, instance=instance)
        if form.is_valid():
            form.save()
            messages.success(request, 'Chatbot rule saved successfully.')
            return redirect('admin_chatbot_manage')
    else:
        form = AIChatbotRuleForm(instance=edit_instance)

    rules = AIChatbot.objects.all().order_by('-chat_id')
    logs = ChatHistory.objects.select_related('matched_rule', 'c_id').order_by('-history_id')[:25]
    return render(
        request,
        'chatbot_app/admin_manage.html',
        {
            'form': form,
            'edit_instance': edit_instance,
            'rules': rules,
            'logs': logs,
        },
    )


@role_required('Admin')
@require_POST
def admin_chatbot_delete(request, chat_id):
    """Delete an AIChatbot rule."""
    rule = get_object_or_404(AIChatbot, chat_id=chat_id)
    rule.delete()
    messages.success(request, f'Chatbot rule #{chat_id} deleted.')
    return redirect('admin_chatbot_manage')


@role_required('Gardener')
def gardener_contribute(request):
    """Allow Gardeners to contribute plant care tips/FAQs into the AIChatbot knowledge base."""
    if request.method == 'POST':
        form = AIChatbotRuleForm(request.POST)
        if form.is_valid():
            form.save()
            messages.success(request, 'Thank you! Your botanical tip is now live in Anvay AI Chatbot.')
            return redirect('gardener_contribute')
    else:
        form = AIChatbotRuleForm()

    rules = AIChatbot.objects.all().order_by('-chat_id')
    return render(
        request,
        'chatbot_app/gardener_contribute.html',
        {'form': form, 'rules': rules},
    )
