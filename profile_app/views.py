from decimal import Decimal
from django.conf import settings
from django.contrib import messages
from django.core.exceptions import ValidationError
from django.db.models import Sum, Q
from django.http import FileResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.csrf import ensure_csrf_cookie
from django.views.decorators.http import require_POST

from chatbot_app.models import AIChatbot, ChatHistory
from order_app.models import Order
from payment_app.models import Payment
from product_app.models import CATEGORY_CHOICES, Product

from .forms import (
    AdminProfileForm,
    AdminRegistrationForm,
    CustomerProfileForm,
    CustomerRegistrationForm,
    GardenerProfileForm,
    GardenerRegistrationForm,
    LoginForm,
)
from .geo import haversine_km, sync_gardener_location
from .models import AccountVerification, Admin, Customer, Gardener, GardenerLocation
from .reports import build_admin_report_context, generate_admin_report_pdf
from .validators import validate_password_strength
from .security import (
    authenticate_actor,
    get_current_actor,
    hash_password,
    login_actor,
    logout_actor,
    refresh_actor_session,
    role_required,
    verify_password,
)


@ensure_csrf_cookie
def landing_page(request):
    """Public botanical landing page with approved products, gardening services, and nearby nurseries."""
    query = request.GET.get('q', '').strip()
    category = request.GET.get('category', '').strip()

    all_approved = Product.objects.filter(is_approved=True).select_related('g_id', 'g_id__location')
    if query:
        all_approved = all_approved.filter(
            Q(p_name__icontains=query)
            | Q(p_description__icontains=query)
            | Q(p_category__icontains=query)
            | Q(g_id__g_business_name__icontains=query)
        )

    if category == 'Service':
        featured_products = all_approved.exclude(p_category='Service').order_by('-p_stock', '-p_id')[:8]
    elif category:
        featured_products = all_approved.filter(p_category=category).order_by('-p_stock', '-p_id')[:8]
    else:
        featured_products = all_approved.exclude(p_category='Service').order_by('-p_stock', '-p_id')[:8]

    featured_services = all_approved.filter(p_category='Service').order_by('-p_stock', '-p_id')[:4]

    # Ensure every gardener has map coordinates for landing preview
    for g in Gardener.objects.all():
        if not hasattr(g, 'location'):
            sync_gardener_location(g)
    nearby_nurseries = GardenerLocation.objects.select_related('gardener').order_by('gardener__g_id')[:4]

    stats = {
        'approved_products': Product.objects.filter(is_approved=True).exclude(p_category='Service').count(),
        'approved_services': Product.objects.filter(is_approved=True, p_category='Service').count(),
        'nurseries': Gardener.objects.count(),
        'happy_customers': Customer.objects.count(),
        'orders_delivered': Order.objects.filter(o_status='Delivered').count(),
    }
    return render(
        request,
        'profile_app/landing.html',
        {
            'featured_products': featured_products,
            'featured_services': featured_services,
            'nearby_nurseries': nearby_nurseries,
            'gardeners_data': _serialize_gardeners(),
            'google_maps_api_key': (getattr(settings, 'GOOGLE_MAPS_API_KEY', '') or '').strip(),
            'categories': [c[0] for c in CATEGORY_CHOICES if c[0] != 'Service'],
            'selected_category': category,
            'query': query,
            'stats': stats,
        },
    )


def login_view(request, role=None):
    """Dedicated role-aware login view validating BCrypt passwords."""
    initial_role = role if role in ('Admin', 'Gardener', 'Customer') else request.GET.get('role', 'Customer')
    if initial_role not in ('Admin', 'Gardener', 'Customer'):
        initial_role = 'Customer'

    if request.method == 'POST':
        form = LoginForm(request.POST)
        if form.is_valid():
            selected_role = form.cleaned_data['role']
            login_id = form.cleaned_data['login_id']
            password = form.cleaned_data['password']
            actor = authenticate_actor(selected_role, login_id, password)
            if actor:
                login_actor(request, selected_role, actor)
                messages.success(request, f'Welcome back, {request.session.get("anvay_name")} ({selected_role})!')
                return redirect('dashboard')
            messages.error(request, f'Invalid {selected_role} login ID or password.')
    else:
        form = LoginForm(initial={'role': initial_role})

    return render(
        request,
        'profile_app/login.html',
        {'form': form, 'active_role': initial_role},
    )


def register_view(request, role='Customer'):
    """Dedicated registration view for Customer, Gardener, and Admin with BCrypt hashing."""
    if role not in ('Customer', 'Gardener', 'Admin'):
        role = 'Customer'

    form_map = {
        'Customer': (CustomerRegistrationForm, 'c_password'),
        'Gardener': (GardenerRegistrationForm, 'g_password'),
        'Admin': (AdminRegistrationForm, 'a_password'),
    }
    form_cls, pwd_attr = form_map[role]

    if request.method == 'POST':
        form = form_cls(request.POST)
        if form.is_valid():
            obj = form.save(commit=False)
            setattr(obj, pwd_attr, hash_password(form.cleaned_data['password']))
            obj.save()
            if role in ('Gardener', 'Customer'):
                pk_val = obj.g_id if role == 'Gardener' else obj.c_id
                AccountVerification.objects.get_or_create(
                    role=role, user_id=pk_val, defaults={'is_verified': False}
                )
            if role == 'Gardener':
                sync_gardener_location(obj)
            login_actor(request, role, obj)
            messages.success(request, f'{role} account created successfully! Welcome to Anvay.')
            return redirect('dashboard')
    else:
        form = form_cls()

    return render(
        request,
        'profile_app/register.html',
        {'form': form, 'active_role': role},
    )


def logout_view(request):
    """Clear session and return to landing page."""
    logout_actor(request)
    messages.info(request, 'You have been signed out safely.')
    return redirect('landing')


@role_required()
def dashboard_view(request):
    """Role-specific dashboard routing for Admin, Gardener, and Customer."""
    role = request.actor_role
    actor = request.actor

    if role == 'Customer':
        my_orders = Order.objects.filter(c_id=actor).select_related('p_id', 'p_id__g_id').order_by('-o_id')
        my_payments = Payment.objects.filter(c_id=actor).select_related('o_id').order_by('-pay_id')
        total_spent = my_payments.filter(pay_status='Paid').aggregate(total=Sum('pay_amount'))['total'] or Decimal('0.00')
        recommended = Product.objects.filter(is_approved=True, p_stock__gt=0).order_by('-p_id')[:4]
        return render(
            request,
            'profile_app/dashboard_customer.html',
            {
                'customer': actor,
                'recent_orders': my_orders[:5],
                'recent_payments': my_payments[:5],
                'order_count': my_orders.count(),
                'active_orders_count': my_orders.exclude(o_status__in=['Delivered', 'Cancelled']).count(),
                'total_spent': total_spent,
                'recommended_products': recommended,
            },
        )

    if role == 'Gardener':
        my_products = Product.objects.filter(g_id=actor).order_by('-p_id')
        my_orders = Order.objects.filter(p_id__g_id=actor).select_related('c_id', 'p_id').order_by('-o_id')
        my_payments = Payment.objects.filter(o_id__p_id__g_id=actor).select_related('o_id', 'c_id').order_by('-pay_id')
        total_earned = my_payments.filter(pay_status='Paid').aggregate(total=Sum('pay_amount'))['total'] or Decimal('0.00')
        verification = AccountVerification.objects.filter(role='Gardener', user_id=actor.g_id).first()
        return render(
            request,
            'profile_app/dashboard_gardener.html',
            {
                'gardener': actor,
                'is_verified': verification.is_verified if verification else False,
                'products': my_products[:6],
                'product_count': my_products.count(),
                'approved_count': my_products.filter(is_approved=True).count(),
                'pending_count': my_products.filter(is_approved=False).count(),
                'low_stock_count': my_products.filter(p_stock__lte=5).count(),
                'recent_orders': my_orders[:6],
                'pending_orders_count': my_orders.filter(o_status='Pending').count(),
                'total_earned': total_earned,
            },
        )

    # Admin dashboard
    period = request.GET.get('period', 'all')
    start_str = request.GET.get('start', '')
    end_str = request.GET.get('end', '')
    report = build_admin_report_context(period=period, start_str=start_str, end_str=end_str)
    if report.get('period_error'):
        messages.error(request, report['period_error'])

    all_orders = Order.objects.select_related('c_id', 'p_id').order_by('-o_id')
    all_payments = Payment.objects.select_related('o_id', 'c_id').order_by('-pay_id')
    paid_total = all_payments.filter(pay_status='Paid').aggregate(total=Sum('pay_amount'))['total'] or Decimal('0.00')
    refunded_total = all_payments.filter(pay_status='Refunded').aggregate(total=Sum('pay_amount'))['total'] or Decimal('0.00')

    status_counts = {
        status: Order.objects.filter(o_status=status).count()
        for status in ['Pending', 'Confirmed', 'Shipped', 'Delivered', 'Cancelled']
    }
    category_counts = {
        cat: Product.objects.filter(p_category=cat).count()
        for cat, _ in CATEGORY_CHOICES
    }

    return render(
        request,
        'profile_app/dashboard_admin.html',
        {
            'admin_user': actor,
            'customer_count': Customer.objects.count(),
            'gardener_count': Gardener.objects.count(),
            'product_count': Product.objects.count(),
            'pending_products': Product.objects.filter(is_approved=False).select_related('g_id')[:6],
            'pending_products_count': Product.objects.filter(is_approved=False).count(),
            'order_count': all_orders.count(),
            'paid_total': paid_total,
            'refunded_total': refunded_total,
            'chatbot_rules_count': AIChatbot.objects.count(),
            'chat_logs_count': ChatHistory.objects.count(),
            'recent_orders': all_orders[:6],
            'status_counts': status_counts,
            'category_counts': category_counts,
            'report': report,
        },
    )


@role_required()
def profile_view(request):
    """Allow Admin, Gardener, and Customer to view and update profile + login_id + optional password."""
    role = request.actor_role
    actor = request.actor

    form_map = {
        'Customer': (CustomerProfileForm, 'c_password'),
        'Gardener': (GardenerProfileForm, 'g_password'),
        'Admin': (AdminProfileForm, 'a_password'),
    }
    form_cls, pwd_attr = form_map[role]

    if request.method == 'POST':
        action = request.POST.get('action', 'update_profile')
        if action == 'change_password':
            form = form_cls(instance=actor)
            current_pwd = request.POST.get('current_password', '')
            new_pwd = request.POST.get('new_password', '')
            confirm_pwd = request.POST.get('confirm_password', '')
            if not verify_password(current_pwd, getattr(actor, pwd_attr)):
                messages.error(request, 'Current password is incorrect.')
            elif new_pwd != confirm_pwd:
                messages.error(request, 'New passwords do not match.')
            else:
                try:
                    validate_password_strength(new_pwd, 'New password')
                except ValidationError as exc:
                    messages.error(request, exc.messages[0])
                else:
                    setattr(actor, pwd_attr, hash_password(new_pwd))
                    actor.save()
                    messages.success(request, 'Password updated securely with BCrypt.')
                    return redirect('profile')
        else:
            form = form_cls(request.POST, instance=actor)
            if form.is_valid():
                updated = form.save()
                if role == 'Gardener':
                    raw_lat = request.POST.get('latitude', '').strip()
                    raw_lng = request.POST.get('longitude', '').strip()
                    raw_city = request.POST.get('city', '').strip()
                    raw_rad = request.POST.get('service_radius_km', '').strip()
                    lat_val = lng_val = rad_val = None
                    if raw_lat and raw_lng:
                        try:
                            lat_val = float(raw_lat)
                            lng_val = float(raw_lng)
                            if not (-90 <= lat_val <= 90 and -180 <= lng_val <= 180):
                                raise ValueError
                        except ValueError:
                            messages.warning(request, 'Ignored invalid GPS coordinates; inferred coordinates from address instead.')
                            lat_val = lng_val = None
                    if raw_rad:
                        try:
                            rad_val = int(raw_rad)
                            if not (1 <= rad_val <= 200):
                                rad_val = None
                        except ValueError:
                            rad_val = None
                    sync_gardener_location(updated, latitude=lat_val, longitude=lng_val, city=raw_city, service_radius_km=rad_val)
                refresh_actor_session(request, role, updated)
                messages.success(request, 'Profile and login ID updated successfully.')
                return redirect('profile')
    else:
        form = form_cls(instance=actor)

    gardener_loc = sync_gardener_location(actor) if role == 'Gardener' and not hasattr(actor, 'location') else getattr(actor, 'location', None)
    return render(
        request,
        'profile_app/profile.html',
        {'form': form, 'role': role, 'actor': actor, 'gardener_loc': gardener_loc},
    )


@role_required('Admin')
def manage_users_view(request):
    """Admin full CRUD and verification table for Gardener and Customer accounts."""
    search = request.GET.get('q', '').strip()
    gardeners = Gardener.objects.all().order_by('-g_id')
    customers = Customer.objects.all().order_by('-c_id')

    if search:
        gardeners = gardeners.filter(
            Q(g_name__icontains=search)
            | Q(g_login_id__icontains=search)
            | Q(g_business_name__icontains=search)
            | Q(g_email__icontains=search)
        )
        customers = customers.filter(
            Q(c_name__icontains=search)
            | Q(c_login_id__icontains=search)
            | Q(c_email__icontains=search)
        )

    verifications = {
        (v.role, v.user_id): v.is_verified
        for v in AccountVerification.objects.all()
    }

    gardener_rows = [
        {
            'obj': g,
            'is_verified': verifications.get(('Gardener', g.g_id), False),
            'product_count': g.products.count(),
        }
        for g in gardeners
    ]
    customer_rows = [
        {
            'obj': c,
            'is_verified': verifications.get(('Customer', c.c_id), False),
            'order_count': c.orders.count(),
        }
        for c in customers
    ]

    return render(
        request,
        'profile_app/manage_users.html',
        {
            'gardener_rows': gardener_rows,
            'customer_rows': customer_rows,
            'search': search,
        },
    )


@role_required('Admin')
@require_POST
def admin_toggle_verify_user(request, role, user_id):
    """Toggle verification status of a Gardener or Customer."""
    if role not in ('Gardener', 'Customer'):
        messages.error(request, 'Invalid user role.')
        return redirect('manage_users')

    if role == 'Gardener':
        get_object_or_404(Gardener, g_id=user_id)
    else:
        get_object_or_404(Customer, c_id=user_id)

    ver, _ = AccountVerification.objects.get_or_create(role=role, user_id=user_id)
    ver.is_verified = not ver.is_verified
    ver.verified_by = request.actor
    ver.save()
    state = 'verified' if ver.is_verified else 'unverified'
    messages.success(request, f'{role} #{user_id} marked as {state}.')
    return redirect('manage_users')


@role_required('Admin')
def admin_create_user(request, role='Customer'):
    """Allow Admin to directly create a verified Gardener or Customer account."""
    if role not in ('Gardener', 'Customer'):
        messages.error(request, 'Invalid user role.')
        return redirect('manage_users')

    form_cls, pwd_attr = (
        (GardenerRegistrationForm, 'g_password')
        if role == 'Gardener'
        else (CustomerRegistrationForm, 'c_password')
    )

    if request.method == 'POST':
        form = form_cls(request.POST)
        if form.is_valid():
            obj = form.save(commit=False)
            setattr(obj, pwd_attr, hash_password(form.cleaned_data['password']))
            obj.save()
            pk_val = obj.g_id if role == 'Gardener' else obj.c_id
            AccountVerification.objects.update_or_create(
                role=role,
                user_id=pk_val,
                defaults={'is_verified': True, 'verified_by': request.actor},
            )
            messages.success(request, f'Created verified {role} account.')
            return redirect('manage_users')
    else:
        form = form_cls()

    return render(
        request,
        'profile_app/admin_create_user.html',
        {'form': form, 'target_role': role},
    )


@role_required('Admin')
def admin_edit_user(request, role, user_id):
    """Admin edit view for any Gardener or Customer account."""
    if role == 'Gardener':
        target = get_object_or_404(Gardener, g_id=user_id)
        form_cls, pwd_attr = GardenerProfileForm, 'g_password'
    elif role == 'Customer':
        target = get_object_or_404(Customer, c_id=user_id)
        form_cls, pwd_attr = CustomerProfileForm, 'c_password'
    else:
        messages.error(request, 'Invalid user role.')
        return redirect('manage_users')

    if request.method == 'POST':
        form = form_cls(request.POST, instance=target)
        new_pwd = request.POST.get('reset_password', '').strip()
        if form.is_valid():
            updated = form.save(commit=False)
            if new_pwd:
                try:
                    validate_password_strength(new_pwd, 'Reset password')
                except ValidationError as exc:
                    messages.error(request, exc.messages[0])
                    return render(
                        request,
                        'profile_app/admin_edit_user.html',
                        {'form': form, 'target_role': role, 'target': target},
                    )
                setattr(updated, pwd_attr, hash_password(new_pwd))
            updated.save()
            messages.success(request, f'{role} account updated successfully.')
            return redirect('manage_users')
    else:
        form = form_cls(instance=target)

    return render(
        request,
        'profile_app/admin_edit_user.html',
        {'form': form, 'target_role': role, 'target': target},
    )


@role_required('Admin')
@require_POST
def admin_delete_user(request, role, user_id):
    """Admin delete view for a Gardener or Customer account."""
    if role == 'Gardener':
        target = get_object_or_404(Gardener, g_id=user_id)
        label = target.g_business_name
    elif role == 'Customer':
        target = get_object_or_404(Customer, c_id=user_id)
        label = target.c_name
    else:
        messages.error(request, 'Invalid user role.')
        return redirect('manage_users')

    AccountVerification.objects.filter(role=role, user_id=user_id).delete()
    target.delete()
    messages.success(request, f'{role} "{label}" removed from platform.')
    return redirect('manage_users')


@role_required('Admin')
def admin_report_view(request):
    """Printable plain-English Platform Executive Summary Report for Admin."""
    report = build_admin_report_context(
        period=request.GET.get('period', 'all'),
        start_str=request.GET.get('start', ''),
        end_str=request.GET.get('end', ''),
    )
    if report.get('period_error'):
        messages.error(request, report['period_error'])
    return render(
        request,
        'profile_app/admin_report.html',
        {'admin_user': request.actor, 'report': report},
    )


@role_required('Admin')
def admin_report_pdf(request):
    """Downloadable A4 PDF Executive Summary Report for Admin."""
    report = build_admin_report_context(
        period=request.GET.get('period', 'all'),
        start_str=request.GET.get('start', ''),
        end_str=request.GET.get('end', ''),
    )
    buffer = generate_admin_report_pdf(report)
    return FileResponse(buffer, as_attachment=True, filename='anvay_admin_executive_report.pdf')


def _serialize_gardeners(lat=None, lng=None, radius_km=None, query='', category=''):
    """Build JSON-serializable Gardener markers & distance metrics for the Maps API."""
    ver_map = {
        v.user_id: v.is_verified
        for v in AccountVerification.objects.filter(role='Gardener')
    }
    qs = Gardener.objects.prefetch_related('products').all().order_by('g_id')
    if query:
        qs = qs.filter(
            Q(g_business_name__icontains=query)
            | Q(g_name__icontains=query)
            | Q(g_addrs__icontains=query)
            | Q(location__city__icontains=query)
        )

    results = []
    for g in qs:
        loc = getattr(g, 'location', None) or sync_gardener_location(g)
        approved_items = [p for p in g.products.all() if p.is_approved]
        if category and not any(p.p_category == category for p in approved_items):
            continue

        service_items = [p for p in approved_items if p.p_category == 'Service']
        product_items = [p for p in approved_items if p.p_category != 'Service']

        dist = haversine_km(lat, lng, loc.latitude, loc.longitude) if (lat is not None and lng is not None) else None
        if dist is not None and radius_km is not None and dist > radius_km:
            continue

        results.append(
            {
                'g_id': g.g_id,
                'business_name': g.g_business_name,
                'owner_name': g.g_name,
                'phone': g.g_phone,
                'address': g.g_addrs,
                'city': loc.city,
                'latitude': loc.latitude,
                'longitude': loc.longitude,
                'service_radius_km': loc.service_radius_km,
                'is_verified': ver_map.get(g.g_id, False),
                'product_count': len(product_items),
                'service_count': len(service_items),
                'services': [
                    {
                        'p_id': s.p_id,
                        'name': s.p_name,
                        'price': str(s.p_price),
                        'url': reverse('product_detail', args=[s.p_id]),
                    }
                    for s in service_items[:4]
                ],
                'catalog_url': f"{reverse('product_catalog')}?q={g.g_business_name}",
                'distance_km': dist,
            }
        )

    if lat is not None and lng is not None:
        results.sort(key=lambda item: (item['distance_km'] if item['distance_km'] is not None else 99999, item['g_id']))
    return results


def nearby_gardeners_page(request):
    """Interactive Map Explorer displaying all Gardeners & Nearby Gardeners Near Me."""
    gardeners_data = _serialize_gardeners()
    gmaps_key = (getattr(settings, 'GOOGLE_MAPS_API_KEY', '') or '').strip()
    return render(
        request,
        'profile_app/nearby_gardeners.html',
        {
            'gardeners_data': gardeners_data,
            'categories': [c[0] for c in CATEGORY_CHOICES],
            'google_maps_api_key': gmaps_key,
            'api_url': reverse('api_nearby_gardeners'),
        },
    )


def api_nearby_gardeners(request):
    """REST JSON Maps API returning nearby Gardeners filtered by coordinates, radius, search, and category."""
    raw_lat = request.GET.get('lat', '').strip()
    raw_lng = request.GET.get('lng', '').strip()
    raw_rad = request.GET.get('radius', '').strip().lower()
    query = request.GET.get('q', '').strip()[:60]
    category = request.GET.get('category', '').strip()

    lat = lng = radius_km = None
    if raw_lat or raw_lng:
        if not (raw_lat and raw_lng):
            return JsonResponse({'error': 'Both lat and lng query parameters are required together.'}, status=400)
        try:
            lat = float(raw_lat)
            lng = float(raw_lng)
            if not (-90.0 <= lat <= 90.0 and -180.0 <= lng <= 180.0):
                raise ValueError
        except ValueError:
            return JsonResponse({'error': 'Coordinates must be valid numbers (lat -90..90, lng -180..180).'}, status=400)

    if raw_rad and raw_rad != 'all':
        try:
            radius_km = float(raw_rad)
            if not (1.0 <= radius_km <= 500.0):
                raise ValueError
        except ValueError:
            return JsonResponse({'error': 'Radius must be between 1 and 500 km.'}, status=400)

    if category and category not in [c[0] for c in CATEGORY_CHOICES]:
        return JsonResponse({'error': 'Invalid category filter.'}, status=400)

    gardeners = _serialize_gardeners(
        lat=lat, lng=lng, radius_km=radius_km, query=query, category=category
    )
    return JsonResponse(
        {
            'count': len(gardeners),
            'center': {'lat': lat, 'lng': lng} if lat is not None else None,
            'radius_km': radius_km,
            'gardeners': gardeners,
        }
    )
