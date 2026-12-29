"""
Usage: python manage.py ensure_superuser
Reads DJANGO_SUPERUSER_USERNAME / DJANGO_SUPERUSER_EMAIL / DJANGO_SUPERUSER_PASSWORD
from the environment and creates that superuser if it doesn't already exist.
Safe to run on every deploy -- skips silently if the user is already there,
so it never errors out build.sh on redeploys.

Needed because Render's free tier has no Shell access, so `createsuperuser`'s
normal interactive prompt isn't available -- this runs as part of the build
instead.
"""
import os

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand


class Command(BaseCommand):
    help = "Create a superuser from env vars if one with that username doesn't already exist"

    def handle(self, *args, **options):
        username = os.environ.get("DJANGO_SUPERUSER_USERNAME")
        email = os.environ.get("DJANGO_SUPERUSER_EMAIL", "")
        password = os.environ.get("DJANGO_SUPERUSER_PASSWORD")

        if not username or not password:
            self.stdout.write(self.style.WARNING(
                "DJANGO_SUPERUSER_USERNAME / DJANGO_SUPERUSER_PASSWORD not set -- skipping."
            ))
            return

        User = get_user_model()

        existing = User.objects.filter(username=username).first()
        if existing:
            changed = False
            if not existing.is_staff:
                existing.is_staff = True
                changed = True
            if not existing.is_superuser:
                existing.is_superuser = True
                changed = True
            if existing.role != User.Role.ADMIN:
                existing.role = User.Role.ADMIN
                changed = True
            if changed:
                existing.save()
            self.stdout.write(self.style.SUCCESS(f"Superuser '{username}' already exists -- ensured admin role."))
            return

        user = User.objects.create_superuser(username=username, email=email, password=password)
        user.role = User.Role.ADMIN
        user.save(update_fields=["role"])
        self.stdout.write(self.style.SUCCESS(f"Created superuser '{username}'."))