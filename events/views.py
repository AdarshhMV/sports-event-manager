# events/views.py
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.shortcuts import render, redirect
from django.utils.dateparse import parse_datetime
from django.utils import timezone
from django.views.decorators.http import require_POST
from django.db.models import Sum, Q, Value
from django.db.models.functions import Coalesce
from django.shortcuts import get_object_or_404
from django.http import HttpResponse
import io
import qrcode

from core.notifications import notification_worker
from core.models import Registration, Sport
from .forms import MatchResultForm
from .models import Booking, Event, MatchResult, NoShowFine, Ticket
from .services import (
    book_spectator_ticket,
    close_event_and_penalize_no_shows,
    evaluate_user_no_shows,
    pay_no_show_fine,
    schedule_event,
    verify_ticket_scan,
)

@login_required
def manage_events(request):
    """
    Sports Admin adds events to the calendar with automatic venue/time conflict detection.
    """
    if request.user.role != 'SPORTS_ADMIN':
        messages.error(request, "Access denied. Only Sports Admins can schedule events.")
        return redirect('home')

    if request.method == 'POST':
        sport_id = request.POST.get('sport')
        title = request.POST.get('title', '').strip()
        venue = request.POST.get('venue', '').strip()
        start_raw = request.POST.get('start_at')
        end_raw = request.POST.get('end_at')
        capacity_raw = request.POST.get('capacity')

        try:
            sport = Sport.objects.get(id=sport_id)
            start_at = parse_datetime(start_raw)
            end_at = parse_datetime(end_raw)
            capacity = int(capacity_raw)

            if not title or not venue or not start_at or not end_at:
                raise ValidationError("All event fields are required.")

            if timezone.is_naive(start_at):
                start_at = timezone.make_aware(start_at)
            if timezone.is_naive(end_at):
                end_at = timezone.make_aware(end_at)

            schedule_event(
                sport=sport,
                title=title,
                venue=venue,
                start_at=start_at,
                end_at=end_at,
                capacity=capacity,
                created_by=request.user,
            )
            messages.success(request, f"Event '{title}' added to the calendar!")
            return redirect('manage_events')

        except Sport.DoesNotExist:
            messages.error(request, "Selected sport does not exist.")
        except (ValueError, TypeError):
            messages.error(request, "Invalid date/time or capacity format.")
        except ValidationError as exc:
            messages.error(request, exc.message)

    sports = Sport.objects.all().order_by('name')
    events = list(Event.objects.select_related('sport').order_by('start_at'))
    results_by_event = {
        result.event_id: result
        for result in MatchResult.objects.filter(event_id__in=[event.id for event in events])
    }
    for event in events:
        event.match_result = results_by_event.get(event.id)
    completed_events = [event for event in events if event.status == 'COMPLETED']

    return render(request, 'events/manage_events.html', {
        'sports': sports,
        'events': events,
        'completed_events': completed_events,
    })

@login_required
def event_list(request):
    """
    FR-TKT-01: Displays upcoming events with live available seat counts,
    user's booking status, team-member eligibility, and unpaid fine status.
    """
    evaluate_user_no_shows(request.user)
    now = timezone.now()
    upcoming_events = (
        Event.objects
        .filter(status='SCHEDULED', start_at__gt=now)
        .select_related('sport')
        .annotate(
            booked_seats=Coalesce(
                Sum('bookings__quantity', filter=Q(bookings__status='CONFIRMED')),
                Value(0)
            )
        )
        .order_by('start_at')
    )

    # Precompute user-specific flags in bulk (avoids N+1 queries)
    user_booked_event_ids = set(
        Booking.objects
        .filter(user=request.user, status='CONFIRMED')
        .values_list('event_id', flat=True)
    )
    user_team_sport_ids = set(
        Registration.objects
        .filter(user=request.user, is_team_member=True)
        .values_list('sport_id', flat=True)
    )
    unpaid_fine = NoShowFine.objects.filter(user=request.user, is_paid=False).first()

    for ev in upcoming_events:
        ev.available_seats = max(0, ev.capacity - ev.booked_seats)
        ev.already_booked = ev.id in user_booked_event_ids
        ev.is_team_member_for_sport = ev.sport_id in user_team_sport_ids

    return render(request, 'events/event_list.html', {
        'events': upcoming_events,
        'unpaid_fine': unpaid_fine,
    })


@login_required
@require_POST
def book_ticket_view(request, event_id):
    """
    FR-TKT-02 & FR-TKT-03: Books 1 spectator ticket per USN and issues a digital ticket.
    """
    try:
        booking, ticket = book_spectator_ticket(user=request.user, event_id=event_id)
        messages.success(
            request,
            f"Ticket confirmed for '{booking.event.title}'! Code: {ticket.ticket_code}"
        )
        notification_worker.enqueue_email(
            subject=f"SPORTICKS ticket: {booking.event.title}",
            message=(
                f"Your ticket for {booking.event.title} is confirmed.\n"
                f"Ticket code: {ticket.ticket_code}\n"
                "Show the QR code in My Tickets at the event entrance."
            ),
            recipient_email=request.user.email,
        )
        return redirect('my_tickets')
    except ValidationError as exc:
        messages.error(request, exc.message)
        return redirect('event_list')


@login_required
def my_tickets(request):
    """
    Displays the logged-in user's booked tickets and any unpaid no-show fines.
    """
    evaluate_user_no_shows(request.user)
    tickets = (
        Ticket.objects
        .filter(booking__user=request.user)
        .select_related('booking__event__sport')
        .order_by('-booking__created_at')
    )
    unpaid_fines = NoShowFine.objects.filter(user=request.user, is_paid=False)
    return render(request, 'events/my_tickets.html', {
        'tickets': tickets,
        'unpaid_fines': unpaid_fines,
    })

@login_required
def ticket_qr_image(request, ticket_code):
    """
    Generates a PNG QR code encoding the unique ticket_code for the ticket owner.
    """
    ticket = get_object_or_404(Ticket, ticket_code=ticket_code, booking__user=request.user)
    qr = qrcode.QRCode(version=1, box_size=8, border=2)
    qr.add_data(ticket.ticket_code)
    qr.make(fit=True)

    img = qr.make_image(fill_color="black", back_color="white")
    buffer = io.BytesIO()
    img.save(buffer, format="PNG")
    return HttpResponse(buffer.getvalue(), content_type="image/png")


@login_required
def scan_ticket_view(request):
    """
    Volunteer / Sports Admin stand scanner: scans QR payload or accepts manual code entry
    and confirms entry atomically.
    """
    if request.user.role not in ('VOLUNTEER', 'SPORTS_ADMIN'):
        messages.error(request, "Access denied. Only Volunteers or Sports Admins can verify tickets.")
        return redirect('home')

    scan_result = None
    if request.method == 'POST':
        ticket_code = request.POST.get('ticket_code', '').strip()
        is_valid, message_text, ticket_obj = verify_ticket_scan(
            ticket_code=ticket_code,
            volunteer_user=request.user
        )
        scan_result = {
            'is_valid': is_valid,
            'message': message_text,
            'ticket': ticket_obj,
        }

    recent_scans = (
        Ticket.objects
        .filter(status='USED', verified_by=request.user)
        .select_related('booking__user', 'booking__event')
        .order_by('-verified_at')[:10]
    )

    return render(request, 'events/scan_ticket.html', {
        'scan_result': scan_result,
        'recent_scans': recent_scans,
    })

@login_required
@require_POST
def close_event_view(request, event_id):
    """
    Sports Admin completes an event and imposes ₹20 fines on all no-show spectators.
    """
    if request.user.role != 'SPORTS_ADMIN':
        messages.error(request, "Access denied.")
        return redirect('home')

    try:
        event, count = close_event_and_penalize_no_shows(event_id=event_id)
        messages.success(
            request,
            f"Event '{event.title}' marked COMPLETED. {count} no-show spectator(s) fined ₹20."
        )
    except (Event.DoesNotExist, ValidationError) as exc:
        messages.error(request, getattr(exc, 'message', "Event not found."))

    return redirect('manage_events')


@login_required
@require_POST
def pay_fine_view(request, fine_id):
    """
    Clears the spectator's ₹20 no-show fine so they regain ticket booking privileges.
    """
    try:
        fine = pay_no_show_fine(user=request.user, fine_id=fine_id)
        messages.success(request, f"₹{fine.amount} no-show fine cleared! You may now book tickets again.")
    except (NoShowFine.DoesNotExist, ValidationError) as exc:
        messages.error(request, getattr(exc, 'message', "Fine record not found."))

    return redirect('my_tickets')


@login_required
@require_POST
def publish_match_result_view(request, event_id):
    if request.user.role != 'SPORTS_ADMIN':
        messages.error(request, "Access denied. Only Sports Admins can publish match results.")
        return redirect('home')

    event = get_object_or_404(Event, id=event_id)
    if event.status != 'COMPLETED':
        messages.error(request, "Match results can only be published for completed events.")
        return redirect('manage_events')

    form = MatchResultForm(request.POST)
    if not form.is_valid():
        for error_list in form.errors.values():
            for error in error_list:
                messages.error(request, error)
        return redirect('manage_events')

    MatchResult.objects.update_or_create(
        event=event,
        defaults={
            **form.cleaned_data,
            'published_by': request.user,
        },
    )
    messages.success(request, f"Results for '{event.title}' published.")
    return redirect('match_results')


def match_results(request):
    results = MatchResult.objects.select_related('event__sport').order_by('-published_at')
    return render(request, 'events/match_results.html', {'results': results})

