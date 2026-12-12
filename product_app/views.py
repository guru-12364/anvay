from decimal import Decimal, InvalidOperation
from django.contrib import messages
from django.db.models import Avg, Count, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from profile_app.models import AccountVerification
from profile_app.security import get_current_actor, role_required

from .forms import ProductForm
from .models import CATEGORY_CHOICES, Product, ProductReview


def product_catalog(request):
    """Browse and search approved products & services by keyword, category, price range, and stock."""
    query = request.GET.get('q', '').strip()
    category = request.GET.get('category', '').strip()
    item_type = request.GET.get('type', 'all').strip().lower()
    if item_type not in ('all', 'products', 'services'):
        item_type = 'all'
    sort = request.GET.get('sort', 'newest')
    min_price = request.GET.get('min_price', '').strip()
    max_price = request.GET.get('max_price', '').strip()
    in_stock = request.GET.get('in_stock') == '1'

    base_approved = Product.objects.filter(is_approved=True)
    products = (
        base_approved
        .select_related('g_id', 'g_id__location')
        .annotate(avg_rating=Avg('reviews__rating'), review_count=Count('reviews'))
    )
    if item_type == 'services' and not category:
        products = products.filter(p_category='Service')
    elif item_type == 'products' and not category:
        products = products.exclude(p_category='Service')
    if category:
        products = products.filter(p_category=category)
    if in_stock:
        products = products.filter(p_stock__gt=0)
    min_dec = None
    max_dec = None
    if min_price:
        try:
            min_dec = Decimal(min_price)
            if min_dec < 0:
                messages.warning(request, 'Minimum price filter cannot be negative.')
                min_dec = None
            else:
                products = products.filter(p_price__gte=min_dec)
        except InvalidOperation:
            messages.warning(request, 'Ignored invalid minimum price filter.')
    if max_price:
        try:
            max_dec = Decimal(max_price)
            if max_dec < 0:
                messages.warning(request, 'Maximum price filter cannot be negative.')
                max_dec = None
            elif min_dec is not None and max_dec < min_dec:
                messages.warning(request, 'Maximum price cannot be less than minimum price.')
            else:
                products = products.filter(p_price__lte=max_dec)
        except InvalidOperation:
            messages.warning(request, 'Ignored invalid maximum price filter.')
    if query:
        products = products.filter(
            Q(p_name__icontains=query)
            | Q(p_description__icontains=query)
            | Q(p_category__icontains=query)
            | Q(g_id__g_business_name__icontains=query)
            | Q(g_id__g_addrs__icontains=query)
        )

    if sort == 'price_asc':
        products = products.order_by('p_price')
    elif sort == 'price_desc':
        products = products.order_by('-p_price')
    elif sort == 'rating':
        products = products.order_by('-avg_rating', '-p_id')
    else:
        products = products.order_by('-p_id')

    return render(
        request,
        'product_app/catalog.html',
        {
            'products': products,
            'categories': [c[0] for c in CATEGORY_CHOICES],
            'selected_category': category,
            'item_type': item_type,
            'total_all_count': base_approved.count(),
            'total_products_count': base_approved.exclude(p_category='Service').count(),
            'total_services_count': base_approved.filter(p_category='Service').count(),
            'query': query,
            'sort': sort,
            'min_price': min_price,
            'max_price': max_price,
            'in_stock': in_stock,
        },
    )


def services_catalog(request):
    """Dedicated Gardening & Landscaping Services showcase displaying all approved services."""
    query = request.GET.get('q', '').strip()
    sort = request.GET.get('sort', 'newest')
    services = (
        Product.objects.filter(is_approved=True, p_category='Service')
        .select_related('g_id', 'g_id__location')
        .annotate(avg_rating=Avg('reviews__rating'), review_count=Count('reviews'))
    )
    if query:
        services = services.filter(
            Q(p_name__icontains=query)
            | Q(p_description__icontains=query)
            | Q(g_id__g_business_name__icontains=query)
            | Q(g_id__g_addrs__icontains=query)
        )
    if sort == 'price_asc':
        services = services.order_by('p_price')
    elif sort == 'price_desc':
        services = services.order_by('-p_price')
    else:
        services = services.order_by('-p_id')

    return render(
        request,
        'product_app/services.html',
        {
            'services': services,
            'query': query,
            'sort': sort,
        },
    )


def product_detail(request, p_id):
    """View product details, care notes, stock availability, reviews, and nursery info."""
    product = get_object_or_404(Product.objects.select_related('g_id'), p_id=p_id)
    role, actor = get_current_actor(request)

    if not product.is_approved:
        is_owner = role == 'Gardener' and actor and product.g_id_id == actor.g_id
        if role != 'Admin' and not is_owner:
            messages.error(request, 'This product is awaiting admin approval.')
            return redirect('product_catalog')

    ver = AccountVerification.objects.filter(role='Gardener', user_id=product.g_id_id).first()
    related_products = (
        Product.objects.filter(is_approved=True, p_category=product.p_category)
        .exclude(p_id=product.p_id)
        .order_by('-p_stock')[:4]
    )
    reviews = product.reviews.select_related('customer').all()
    rating_summary = reviews.aggregate(avg=Avg('rating'), count=Count('review_id'))
    my_review = reviews.filter(customer=actor).first() if role == 'Customer' and actor else None

    return render(
        request,
        'product_app/detail.html',
        {
            'product': product,
            'nursery_verified': ver.is_verified if ver else False,
            'related_products': related_products,
            'reviews': reviews,
            'avg_rating': rating_summary['avg'],
            'review_count': rating_summary['count'],
            'my_review': my_review,
        },
    )


@role_required('Customer')
@require_POST
def add_product_review(request, p_id):
    """Allow a Customer to submit or update a star rating & review on an approved product."""
    product = get_object_or_404(Product, p_id=p_id, is_approved=True)
    try:
        rating = int(request.POST.get('rating', 5))
        if not 1 <= rating <= 5:
            raise ValueError
    except ValueError:
        messages.error(request, 'Rating must be between 1 and 5 stars.')
        return redirect('product_detail', p_id=p_id)

    comment = ' '.join((request.POST.get('comment') or '').split())
    if len(comment) < 5 or len(comment) > 250:
        messages.error(request, 'Review comment must be between 5 and 250 characters.')
        return redirect('product_detail', p_id=p_id)

    ProductReview.objects.update_or_create(
        product=product,
        customer=request.actor,
        defaults={'rating': rating, 'comment': comment},
    )
    messages.success(request, 'Thank you! Your review has been published.')
    return redirect('product_detail', p_id=p_id)


@role_required('Gardener')
def gardener_products(request):
    """List and manage all products belonging to the logged-in Gardener."""
    products = Product.objects.filter(g_id=request.actor).order_by('-p_id')
    return render(
        request,
        'product_app/gardener_products.html',
        {'products': products},
    )


@role_required('Gardener')
def add_product(request):
    """Allow a Gardener to list a new plant, supply, or service (is_approved=False)."""
    if request.method == 'POST':
        form = ProductForm(request.POST, request.FILES)
        if form.is_valid():
            product = form.save(commit=False)
            product.g_id = request.actor
            product.is_approved = False
            product.save()
            messages.success(
                request,
                f'"{product.p_name}" submitted! It will appear in the catalog once approved by Admin.',
            )
            return redirect('gardener_products')
    else:
        form = ProductForm()

    return render(
        request,
        'product_app/product_form.html',
        {'form': form, 'mode': 'Add'},
    )


@role_required('Gardener', 'Admin')
def edit_product(request, p_id):
    """Allow owning Gardener or Admin to modify product details and care notes."""
    product = get_object_or_404(Product, p_id=p_id)
    if request.actor_role == 'Gardener' and product.g_id_id != request.actor.g_id:
        messages.error(request, 'You can only modify your own products.')
        return redirect('gardener_products')

    if request.method == 'POST':
        form = ProductForm(request.POST, request.FILES, instance=product)
        if form.is_valid():
            updated = form.save()
            messages.success(request, f'"{updated.p_name}" updated successfully.')
            return redirect('admin_product_approvals' if request.actor_role == 'Admin' else 'gardener_products')
    else:
        form = ProductForm(instance=product)

    return render(
        request,
        'product_app/product_form.html',
        {'form': form, 'mode': 'Edit', 'product': product},
    )


@role_required('Gardener')
@require_POST
def update_stock(request, p_id):
    """Real-time stock update for a Gardener's own product."""
    product = get_object_or_404(Product, p_id=p_id, g_id=request.actor)
    try:
        new_stock = int(request.POST.get('p_stock', product.p_stock))
        if new_stock < 0 or new_stock > 100000:
            raise ValueError
    except (TypeError, ValueError):
        messages.error(request, 'Stock must be a whole number between 0 and 1,00,000.')
        return redirect('gardener_products')

    product.p_stock = new_stock
    product.save(update_fields=['p_stock'])
    messages.success(request, f'Stock for "{product.p_name}" updated to {new_stock}.')
    return redirect('gardener_products')


@role_required('Gardener', 'Admin')
@require_POST
def delete_product(request, p_id):
    """Delete a product (Gardener owns it, or Admin removes inappropriate listing)."""
    product = get_object_or_404(Product, p_id=p_id)
    if request.actor_role == 'Gardener' and product.g_id_id != request.actor.g_id:
        messages.error(request, 'You can only delete your own products.')
        return redirect('gardener_products')

    name = product.p_name
    product.delete()
    messages.success(request, f'Product "{name}" has been deleted.')
    return redirect('admin_product_approvals' if request.actor_role == 'Admin' else 'gardener_products')


@role_required('Admin')
def admin_product_approvals(request):
    """Admin review queue to approve, unapprove, or remove Gardener products."""
    status_filter = request.GET.get('status', 'all')
    products = Product.objects.select_related('g_id').order_by('is_approved', '-p_id')
    if status_filter == 'pending':
        products = products.filter(is_approved=False)
    elif status_filter == 'approved':
        products = products.filter(is_approved=True)

    return render(
        request,
        'product_app/admin_approvals.html',
        {
            'products': products,
            'status_filter': status_filter,
            'pending_count': Product.objects.filter(is_approved=False).count(),
            'approved_count': Product.objects.filter(is_approved=True).count(),
        },
    )


@role_required('Admin')
@require_POST
def toggle_product_approval(request, p_id):
    """Toggle is_approved flag on a product."""
    product = get_object_or_404(Product, p_id=p_id)
    product.is_approved = not product.is_approved
    product.save(update_fields=['is_approved'])
    state = 'approved' if product.is_approved else 'moved to pending'
    messages.success(request, f'"{product.p_name}" {state}.')
    return redirect('admin_product_approvals')
