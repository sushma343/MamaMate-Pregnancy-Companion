from django.db.models import Q
from django.contrib.auth import get_user_model
from .models import ChatMessage


def unread_chat_count(request):
    """Adds {{ unread_chat_count }} to every template's context automatically."""
    user = getattr(request, "user", None)
    if not user or not user.is_authenticated:
        return {}

    count = ChatMessage.objects.filter(
        Q(assignment__mother=user) | Q(assignment__doctor=user),
        is_read=False, assignment__is_active=True,
    ).exclude(sender=user).count()

    result = {"unread_chat_count": count}

    user = getattr(request, "user", None)
    if user and user.is_authenticated and getattr(user, "is_hospital_admin", lambda: False)():
        User = get_user_model()
        result["pending_staff_count"] = User.objects.filter(
            role__in=["doctor", "data_entry"], is_active=False,
        ).count()
    else:
        result["pending_staff_count"] = 0

    return result