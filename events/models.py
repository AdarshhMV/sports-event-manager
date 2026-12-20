# events/models.py
import secrets
import string
from django.conf import settings
from django.db import models
from django.db.models import Q, F
from core.models import Sport


class Event(models.Model):
    STATUS_CHOICES = [
        ('SCHEDULED', 'Scheduled'),
        ('COMPLETED', 'Completed'),
        ('CANCELLED', 'Cancelled'),
    ]

    sport = models.ForeignKey(Sport, on_delete=models.CASCADE, related_name='events')
    title = models.CharField(max_length=150)  # e.g., "Inter-Dept Football Semi-Final"
    venue = models.CharField(max_length=100)  # e.g., "Main Ground", "Indoor Stadium"
    start_at = models.DateTimeField()
    end_at = models.DateTimeField()
    capacity = models.PositiveIntegerField()
    status = models.CharField(max_length=15, choices=STATUS_CHOICES, default='SCHEDULED')
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        related_name='created_events'
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [
            models.Index(fields=['venue', 'start_at', 'end_at', 'status'], name='idx_event_venue_time'),
        ]
        constraints = [
            models.CheckConstraint(condition=Q(capacity__gt=0), name='chk_event_capacity_positive'),
            models.CheckConstraint(condition=Q(end_at__gt=F('start_at')), name='chk_event_valid_interval'),
        ]

    def __str__(self):
        return f"{self.title} ({self.sport.name}) @ {self.venue}"


class Booking(models.Model):
    STATUS_CHOICES = [
        ('CONFIRMED', 'Confirmed'),
        ('CANCELLED', 'Cancelled'),
    ]

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='ticket_bookings'
    )
    event = models.ForeignKey(Event, on_delete=models.CASCADE, related_name='bookings')
    quantity = models.PositiveSmallIntegerField(default=1)
    status = models.CharField(max_length=15, choices=STATUS_CHOICES, default='CONFIRMED')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [
            models.Index(fields=['event', 'status'], name='idx_booking_event_status'),
        ]
        constraints = [
            models.UniqueConstraint(fields=['user', 'event'], name='uq_one_ticket_per_usn_event'),
            models.CheckConstraint(condition=Q(quantity=1), name='chk_booking_single_ticket'),
        ]

    def __str__(self):
        return f"Booking #{self.id} - {self.user.srn} -> {self.event.title}"


def generate_ticket_code():
    alphabet = string.ascii_uppercase + string.digits
    while True:
        code = "".join(secrets.choice(alphabet) for _ in range(4))
        if not Ticket.objects.filter(ticket_code=code).exists():
            return code


class Ticket(models.Model):
    STATUS_CHOICES = [
        ('ISSUED', 'Issued (Not Entered)'),
        ('USED', 'Used (Entered)'),
        ('NO_SHOW', 'No-Show (Absent)'),
    ]

    booking = models.OneToOneField(Booking, on_delete=models.CASCADE, related_name='ticket')
    ticket_code = models.CharField(max_length=64, unique=True, default=generate_ticket_code)
    status = models.CharField(max_length=15, choices=STATUS_CHOICES, default='ISSUED')
    verified_at = models.DateTimeField(null=True, blank=True)
    verified_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='scanned_tickets'
    )

    def __str__(self):
        return f"{self.ticket_code} [{self.status}]"


class NoShowFine(models.Model):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='no_show_fines'
    )
    ticket = models.OneToOneField(Ticket, on_delete=models.CASCADE, related_name='fine')
    amount = models.DecimalField(max_digits=6, decimal_places=2, default=20.00)
    is_paid = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    paid_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        indexes = [
            models.Index(fields=['user', 'is_paid'], name='idx_fine_user_unpaid'),
        ]

    def __str__(self):
        state = "PAID" if self.is_paid else "UNPAID"
        return f"Fine ₹{self.amount} ({state}) - {self.user.srn}"


class MatchResult(models.Model):
    event = models.OneToOneField(Event, on_delete=models.CASCADE, related_name='result')
    team_a_name = models.CharField(max_length=100)
    team_b_name = models.CharField(max_length=100)
    team_a_score = models.CharField(max_length=50)
    team_b_score = models.CharField(max_length=50)
    winner = models.CharField(max_length=100)
    remarks = models.TextField(blank=True)
    published_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        related_name='published_results'
    )
    published_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"{self.event.title}: {self.team_a_name} vs {self.team_b_name} (Winner: {self.winner})"