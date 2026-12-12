from functools import wraps
import bcrypt
from django.contrib import messages
from django.http import JsonResponse
from django.shortcuts import redirect
from .models import Admin, Gardener, Customer

SESSION_USER_ID = 'anvay_user_id'
SESSION_ROLE = 'anvay_role'
SESSION_LOGIN_ID = 'anvay_login_id'
SESSION_NAME = 'anvay_name'

ROLE_MODEL_MAP = {
    'Admin': (Admin, 'a_id', 'a_login_id', 'a_name', 'a_password'),
    'Gardener': (Gardener, 'g_id', 'g_login_id', 'g_name', 'g_password'),
    'Customer': (Customer, 'c_id', 'c_login_id', 'c_name', 'c_password'),
}


def hash_password(raw_password: str) -> str:
    """Hash a plaintext password using BCrypt."""
    hashed = bcrypt.hashpw(raw_password.encode('utf-8'), bcrypt.gensalt())
    return hashed.decode('utf-8')


def verify_password(raw_password: str, hashed_password: str) -> bool:
    """Verify a plaintext password against a stored BCrypt hash."""
    if not raw_password or not hashed_password:
        return False
    try:
        return bcrypt.checkpw(raw_password.encode('utf-8'), hashed_password.encode('utf-8'))
    except (ValueError, TypeError):
        return False


def login_actor(request, role: str, user_obj):
    """Persist authenticated actor identity and role into Django session."""
    _, pk_field, login_field, name_field, _ = ROLE_MODEL_MAP[role]
    request.session[SESSION_USER_ID] = getattr(user_obj, pk_field)
    request.session[SESSION_ROLE] = role
    request.session[SESSION_LOGIN_ID] = getattr(user_obj, login_field)
    request.session[SESSION_NAME] = getattr(user_obj, name_field)
    request.session.modified = True


def refresh_actor_session(request, role: str, user_obj):
    """Synchronize session details after dynamic profile/login_id updates."""
    if request.session.get(SESSION_ROLE) == role:
        _, pk_field, login_field, name_field, _ = ROLE_MODEL_MAP[role]
        if request.session.get(SESSION_USER_ID) == getattr(user_obj, pk_field):
            request.session[SESSION_LOGIN_ID] = getattr(user_obj, login_field)
            request.session[SESSION_NAME] = getattr(user_obj, name_field)
            request.session.modified = True


def logout_actor(request):
    """Clear actor authentication keys and cart from session."""
    for key in (SESSION_USER_ID, SESSION_ROLE, SESSION_LOGIN_ID, SESSION_NAME, 'cart'):
        request.session.pop(key, None)
    request.session.modified = True


def get_current_actor(request):
    """Return (role, user_obj) for the currently logged-in actor, or (None, None)."""
    role = request.session.get(SESSION_ROLE)
    user_id = request.session.get(SESSION_USER_ID)
    if not role or not user_id or role not in ROLE_MODEL_MAP:
        return None, None
    model_cls, pk_field, _, _, _ = ROLE_MODEL_MAP[role]
    user_obj = model_cls.objects.filter(**{pk_field: user_id}).first()
    if user_obj is None:
        logout_actor(request)
        return None, None
    return role, user_obj


def authenticate_actor(role: str, login_id: str, raw_password: str):
    """Validate login_id and BCrypt password for the given role."""
    if role not in ROLE_MODEL_MAP:
        return None
    model_cls, _, login_field, _, pwd_field = ROLE_MODEL_MAP[role]
    user_obj = model_cls.objects.filter(**{login_field: login_id.strip()}).first()
    if user_obj and verify_password(raw_password, getattr(user_obj, pwd_field)):
        return user_obj
    return None


def role_required(*allowed_roles, json_response: bool = False):
    """Protect a view so only specified Anvay roles can access it."""
    def decorator(view_func):
        @wraps(view_func)
        def _wrapped(request, *args, **kwargs):
            role, user_obj = get_current_actor(request)
            if not user_obj:
                if json_response:
                    return JsonResponse({'error': 'Authentication required.'}, status=401)
                messages.warning(request, 'Please sign in to continue.')
                return redirect('login')
            if allowed_roles and role not in allowed_roles:
                if json_response:
                    return JsonResponse({'error': 'Forbidden for your role.'}, status=403)
                messages.error(request, f'Access denied for {role} account.')
                return redirect('dashboard')
            request.actor_role = role
            request.actor = user_obj
            return view_func(request, *args, **kwargs)
        return _wrapped
    return decorator
