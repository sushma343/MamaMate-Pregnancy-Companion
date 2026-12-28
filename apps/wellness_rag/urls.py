from django.urls import path
from .views import public_chat, wellness_chat_page

urlpatterns = [
    path("", wellness_chat_page, name="wellness-chat"),
    path("assistant/", public_chat, name="public-chat"),
]
