from .permissions import is_admin


def roles(request):
    """Expose `is_admin` to every template so buttons can be hidden for read-only users."""
    return {'is_admin': is_admin(request.user)}
