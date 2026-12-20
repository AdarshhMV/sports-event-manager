from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand
from django.utils import timezone

from events.models import Ticket
from events.services import evaluate_user_no_shows


class Command(BaseCommand):
    help = "Mark expired issued tickets as no-shows and create their fines."

    def handle(self, *args, **options):
        user_ids = (
            Ticket.objects
            .filter(
                booking__status='CONFIRMED',
                booking__event__end_at__lt=timezone.now(),
                status='ISSUED',
            )
            .exclude(booking__event__status='CANCELLED')
            .values_list('booking__user_id', flat=True)
            .distinct()
        )
        processed = 0
        User = get_user_model()
        users = User.objects.filter(pk__in=user_ids)
        for user in users:
            evaluate_user_no_shows(user)
            processed += 1

        self.stdout.write(self.style.SUCCESS(f"Processed no-show tickets for {processed} user(s)."))
