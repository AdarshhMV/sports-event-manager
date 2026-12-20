# events/services.py
from django.db import transaction
from django.core.exceptions import ValidationError
from .models import Event
from django.db import IntegrityError
from django.db.models import Sum
from django.utils import timezone
from core.models import Registration
from .models import Booking, Ticket, NoShowFine, generate_ticket_code

def find_venue_conflict(venue: str, start_at, end_at, exclude_event_id=None):
    """
    DSA: Sorted per-venue interval list + strict overlap predicate O(n).
    Allows back-to-back events (new_start == existing.end_at), rejects any overlap.
    """
    if start_at >= end_at:
        raise ValidationError("End time must be strictly after start time.")

    # Uses composite index idx_event_venue_time (venue, start_at, end_at, status)
    active_events = (
        Event.objects
        .filter(venue__iexact=venue.strip(), status='SCHEDULED')
        .order_by('start_at')
    )
    if exclude_event_id:
        active_events = active_events.exclude(id=exclude_event_id)

    for existing in active_events:
        # Early exit optimization since intervals are sorted by start_at
        if existing.start_at >= end_at:
            break
        # Strict interval overlap predicate
        if start_at < existing.end_at and existing.start_at < end_at:
            return existing

    return None


@transaction.atomic
def schedule_event(*, sport, title: str, venue: str, start_at, end_at, capacity: int, created_by):
    """
    Atomically checks capacity + venue/time conflicts and inserts the Event.
    """
    if capacity <= 0:
        raise ValidationError("Capacity must be greater than zero.")

    clean_venue = venue.strip()
    conflict = find_venue_conflict(clean_venue, start_at, end_at)
    if conflict:
        raise ValidationError(
            f"Venue conflict: '{conflict.title}' is already scheduled at {conflict.venue} "
            f"from {conflict.start_at.strftime('%d %b %H:%M')} to {conflict.end_at.strftime('%H:%M')}."
        )

    event = Event.objects.create(
        sport=sport,
        title=title.strip(),
        venue=clean_venue,
        start_at=start_at,
        end_at=end_at,
        capacity=capacity,
        created_by=created_by,
    )
    return event

@transaction.atomic
def book_spectator_ticket(*, user, event_id: int):
    # 0. Automatically convert any past un-scanned tickets for ended events into NO_SHOW + ₹20 fine
    evaluate_user_no_shows(user)

    # 1. Block spectator if they have an unpaid ₹20 no-show fine
    unpaid_fine = NoShowFine.objects.filter(user=user, is_paid=False).first()
    if unpaid_fine:
        raise ValidationError(
            f"Booking blocked: You have an unpaid ₹{unpaid_fine.amount} no-show fine from "
            f"'{unpaid_fine.ticket.booking.event.title}'. Please clear your fine first."
        )

    # 2. Lock parent Event row so concurrent bookings serialize cleanly
    try:
        event = Event.objects.select_for_update().get(id=event_id)
    except Event.DoesNotExist:
        raise ValidationError("Event not found.")

    if event.status != 'SCHEDULED' or event.start_at <= timezone.now():
        raise ValidationError("Ticket booking is closed for this event.")

    # 3. Cross-engine read (E2): Exclude team members of this sport
    is_player = Registration.objects.filter(
        user=user,
        sport=event.sport,
        is_team_member=True
    ).exists()
    if is_player:
        raise ValidationError(
            f"Selected team members for {event.sport.name} cannot book spectator tickets."
        )

    # 4. Enforce 1 ticket per USN (user) per event
    if Booking.objects.filter(user=user, event=event, status='CONFIRMED').exists():
        raise ValidationError("You have already booked your 1 allowed ticket for this event.")

    # 5. Transactional capacity check: available = capacity - held_seats
    held_seats = (
        Booking.objects
        .filter(event=event, status='CONFIRMED')
        .aggregate(total=Sum('quantity'))['total'] or 0
    )
    if held_seats + 1 > event.capacity:
        raise ValidationError("Sorry, this event is sold out (capacity reached).")

    # 6. Insert Booking and issue digital Ticket atomically
    try:
        booking = Booking.objects.create(
            user=user,
            event=event,
            quantity=1,
            status='CONFIRMED'
        )
    except IntegrityError:
        raise ValidationError("Duplicate booking detected for your USN on this event.")

    ticket = None
    for _ in range(5):
        ticket_code = generate_ticket_code()
        try:
            with transaction.atomic():
                ticket = Ticket.objects.create(
                    booking=booking,
                    ticket_code=ticket_code,
                    status='ISSUED',
                )
            break
        except IntegrityError:
            if not Ticket.objects.filter(ticket_code=ticket_code).exists():
                raise
    if ticket is None:
        raise ValidationError("Unable to issue a unique ticket code. Please try again.")
    return booking, ticket

def verify_ticket_scan(*, ticket_code: str, volunteer_user):
    """
    DBMS / Cybersecurity: Atomic conditional UPDATE (ISSUED -> USED).
    Prevents ticket replay and concurrent double-scans at the stand.
    """
    clean_code = ticket_code.strip().upper()
    if not clean_code:
        return False, "Empty ticket code.", None

    now = timezone.now()

    # Atomic single-statement conditional transition: ISSUED -> USED
    updated_count = (
        Ticket.objects
        .filter(ticket_code__iexact=clean_code, status='ISSUED')
        .update(
            status='USED',
            verified_at=now,
            verified_by=volunteer_user,
        )
    )

    if updated_count == 1:
        ticket = Ticket.objects.select_related('booking__user', 'booking__event').get(ticket_code__iexact=clean_code)
        return True, f"ENTRY CONFIRMED: {ticket.booking.user.full_name} ({ticket.booking.user.srn})", ticket

    # Conditional update affected 0 rows -> diagnose exact reason
    existing = Ticket.objects.select_related('booking__user', 'booking__event').filter(ticket_code__iexact=clean_code).first()
    if not existing:
        return False, "INVALID TICKET: Code not found in system.", None
    if existing.status == 'USED':
        scanned_time = existing.verified_at.strftime('%H:%M:%S') if existing.verified_at else 'earlier'
        return False, f"REJECTED (REPLAY): Ticket already scanned at {scanned_time}.", existing
    if existing.status == 'NO_SHOW':
        return False, "REJECTED: Ticket expired and marked as NO-SHOW.", existing

    return False, f"REJECTED: Ticket status is {existing.status}.", existing

@transaction.atomic
def evaluate_user_no_shows(user):
    """
    Checks if the user has any un-scanned (ISSUED) tickets for events whose end_at
    has already passed, marks them NO_SHOW, and creates a ₹20 NoShowFine.
    """
    now = timezone.now()
    missed_tickets = (
        Ticket.objects
        .select_for_update()
        .filter(
            booking__user=user,
            booking__status='CONFIRMED',
            status='ISSUED',
            booking__event__end_at__lt=now,
        )
        .exclude(booking__event__status='CANCELLED')
    )

    for ticket in missed_tickets:
        ticket.status = 'NO_SHOW'
        ticket.save(update_fields=['status'])
        NoShowFine.objects.get_or_create(
            user=user,
            ticket=ticket,
            defaults={'amount': 20.00, 'is_paid': False}
        )


@transaction.atomic
def close_event_and_penalize_no_shows(*, event_id: int):
    """
    Sports Admin action: Marks an event COMPLETED and penalizes all un-scanned
    (ISSUED) tickets as NO_SHOW with a ₹20 fine.
    """
    event = Event.objects.select_for_update().get(id=event_id)
    if event.status == 'CANCELLED':
        raise ValidationError("Cannot process no-shows for a cancelled event.")

    event.status = 'COMPLETED'
    event.save(update_fields=['status'])

    missed_tickets = (
        Ticket.objects
        .select_for_update()
        .select_related('booking__user')
        .filter(
            booking__event=event,
            booking__status='CONFIRMED',
            status='ISSUED',
        )
    )

    penalized_count = 0
    for ticket in missed_tickets:
        ticket.status = 'NO_SHOW'
        ticket.save(update_fields=['status'])
        NoShowFine.objects.get_or_create(
            user=ticket.booking.user,
            ticket=ticket,
            defaults={'amount': 20.00, 'is_paid': False}
        )
        penalized_count += 1

    return event, penalized_count


@transaction.atomic
def pay_no_show_fine(*, user, fine_id: int):
    """
    Sandbox/Simulated fine payment clearance: marks the ₹20 fine as paid so the
    spectator can book tickets for upcoming matches again.
    """
    fine = NoShowFine.objects.select_for_update().get(id=fine_id, user=user)
    if fine.is_paid:
        raise ValidationError("This fine has already been paid.")

    fine.is_paid = True
    fine.paid_at = timezone.now()
    fine.save(update_fields=['is_paid', 'paid_at'])
    return fine