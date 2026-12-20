"""Role helpers: administrators (staff users) manage records, everyone else is read-only."""
from functools import wraps

from django.contrib import messages
from django.contrib.auth.views import redirect_to_login
from django.shortcuts import redirect


def is_admin(user):
    """True for signed-in staff users and superusers."""
    return bool(user.is_authenticated and (user.is_staff or user.is_superuser))


def admin_required(view):
    """Allow only administrators. Anonymous users go to the login page; other users are
    sent back with an explanation instead of seeing a bare 403 page."""
    @wraps(view)
    def wrapper(request, *args, **kwargs):
        if not request.user.is_authenticated:
            return redirect_to_login(request.get_full_path())
        if not is_admin(request.user):
            messages.error(request, 'Only administrators can add, change or delete records.')
            slug = kwargs.get('slug')
            return redirect('ITAMS:module_list', slug=slug) if slug else redirect('ITAMS:dashboard')
        return view(request, *args, **kwargs)
    return wrapper
