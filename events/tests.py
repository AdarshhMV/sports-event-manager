import threading
from io import StringIO
from datetime import timedelta
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.core.management import call_command
from django.db import connections
from django.test import TestCase, TransactionTestCase, skipUnlessDBFeature
from django.urls import reverse
from django.utils import timezone
from unittest.mock import patch

from accounts.models import User
from core.models import Registration, Sport
from .models import Booking, Event, MatchResult, NoShowFine, Ticket
from .services import (
    book_spectator_ticket,
    evaluate_user_no_shows,
    find_venue_conflict,
    pay_no_show_fine,
    schedule_event,
    verify_ticket_scan,
)


class EventServiceTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_user(
            srn="ADM100", email="admin100@kle.edu", password="Password@123",
            full_name="Sports Admin", role="SPORTS_ADMIN", is_verified=True,
        )
        self.student = User.objects.create_user(
            srn="STU100", email="student100@kle.edu", password="Password@123",
            full_name="Student", role="STUDENT", is_verified=True,
        )
        self.other_student = User.objects.create_user(
            srn="STU101", email="student101@kle.edu", password="Password@123",
            full_name="Other Student", role="STUDENT", is_verified=True,
        )
        self.volunteer = User.objects.create_user(
            srn="VOL100", email="volunteer100@kle.edu", password="Password@123",
            full_name="Volunteer", role="VOLUNTEER", is_verified=True,
        )
        self.sport = Sport.objects.create(name="Basketball")
        self.start = timezone.now() + timedelta(hours=3)
        self.event = schedule_event(
            sport=self.sport,
            title="Basketball Championship",
            venue="Indoor Court",
            start_at=self.start,
            end_at=self.start + timedelta(hours=1),
            capacity=2,
            created_by=self.admin,
        )

    def test_venue_scan_rejects_overlap_and_allows_back_to_back(self):
        self.assertIsNotNone(find_venue_conflict(
            "Indoor Court",
            self.start + timedelta(minutes=30),
            self.start + timedelta(hours=2),
        ))
        self.assertIsNone(find_venue_conflict(
            "Indoor Court",
            self.start + timedelta(hours=1),
            self.start + timedelta(hours=2),
        ))

    def test_schedule_rejects_non_positive_capacity(self):
        with self.assertRaisesMessage(ValidationError, "Capacity must be greater than zero."):
            schedule_event(
                sport=self.sport,
                title="Invalid Event",
                venue="Another Court",
                start_at=self.start,
                end_at=self.start + timedelta(hours=1),
                capacity=0,
                created_by=self.admin,
            )

    def test_booking_enforces_capacity_duplicate_and_team_member_rules(self):
        book_spectator_ticket(user=self.student, event_id=self.event.id)
        with self.assertRaisesMessage(ValidationError, "already booked"):
            book_spectator_ticket(user=self.student, event_id=self.event.id)

        Registration.objects.create(
            user=self.other_student,
            sport=self.sport,
            branch="cs",
            year="1",
            is_team_member=True,
        )
        with self.assertRaisesMessage(ValidationError, "Selected team members"):
            book_spectator_ticket(user=self.other_student, event_id=self.event.id)

        second_sport = Sport.objects.create(name="Tennis")
        second_event = schedule_event(
            sport=second_sport,
            title="Second Match",
            venue="Field",
            start_at=self.start + timedelta(days=1),
            end_at=self.start + timedelta(days=1, hours=1),
            capacity=1,
            created_by=self.admin,
        )
        book_spectator_ticket(user=self.other_student, event_id=second_event.id)
        with self.assertRaisesMessage(ValidationError, "sold out"):
            book_spectator_ticket(user=self.volunteer, event_id=second_event.id)

    def test_scan_is_case_insensitive_and_replay_safe(self):
        _, ticket = book_spectator_ticket(user=self.student, event_id=self.event.id)
        self.assertRegex(ticket.ticket_code, r'^[A-Z0-9]{4}$')
        success, _, _ = verify_ticket_scan(
            ticket_code=f" {ticket.ticket_code.lower()} ",
            volunteer_user=self.volunteer,
        )
        self.assertTrue(success)
        replay_success, message, _ = verify_ticket_scan(
            ticket_code=ticket.ticket_code.lower(),
            volunteer_user=self.volunteer,
        )
        self.assertFalse(replay_success)
        self.assertIn("REPLAY", message)

    def test_qr_view_returns_png_only_to_ticket_owner(self):
        _, ticket = book_spectator_ticket(user=self.student, event_id=self.event.id)
        self.client.force_login(self.student)
        response = self.client.get(reverse('ticket_qr_image', args=[ticket.ticket_code]))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response['Content-Type'], 'image/png')
        self.assertTrue(response.content.startswith(b'\x89PNG\r\n\x1a\n'))

        self.client.force_login(self.other_student)
        denied = self.client.get(reverse('ticket_qr_image', args=[ticket.ticket_code]))
        self.assertEqual(denied.status_code, 404)

    def test_expired_ticket_fine_blocks_booking_until_paid(self):
        past_end = timezone.now() - timedelta(hours=1)
        past_event = Event.objects.create(
            sport=self.sport,
            title="Past Match",
            venue="Old Court",
            start_at=past_end - timedelta(hours=1),
            end_at=past_end,
            capacity=10,
            status="COMPLETED",
            created_by=self.admin,
        )
        old_booking = Booking.objects.create(user=self.student, event=past_event)
        old_ticket = Ticket.objects.create(booking=old_booking)

        evaluate_user_no_shows(self.student)
        old_ticket.refresh_from_db()
        fine = NoShowFine.objects.get(ticket=old_ticket)
        self.assertEqual(old_ticket.status, "NO_SHOW")
        self.assertEqual(fine.amount, Decimal("20.00"))
        self.assertFalse(fine.is_paid)

        with self.assertRaisesMessage(ValidationError, "unpaid"):
            book_spectator_ticket(user=self.student, event_id=self.event.id)
        pay_no_show_fine(user=self.student, fine_id=fine.id)
        book_spectator_ticket(user=self.student, event_id=self.event.id)

    def test_my_tickets_automatically_marks_expired_issued_tickets(self):
        past_end = timezone.now() - timedelta(hours=1)
        past_event = Event.objects.create(
            sport=self.sport,
            title="Completed Match",
            venue="Past Court",
            start_at=past_end - timedelta(hours=1),
            end_at=past_end,
            capacity=10,
            status="COMPLETED",
            created_by=self.admin,
        )
        booking = Booking.objects.create(user=self.student, event=past_event)
        ticket = Ticket.objects.create(booking=booking)
        self.client.force_login(self.student)

        response = self.client.get(reverse('my_tickets'))

        self.assertEqual(response.status_code, 200)
        ticket.refresh_from_db()
        self.assertEqual(ticket.status, "NO_SHOW")
        self.assertTrue(NoShowFine.objects.filter(ticket=ticket, is_paid=False).exists())

    def test_scheduled_no_show_command_processes_expired_tickets(self):
        past_end = timezone.now() - timedelta(hours=1)
        past_event = Event.objects.create(
            sport=self.sport,
            title="Scheduled Processing Match",
            venue="Past Court",
            start_at=past_end - timedelta(hours=1),
            end_at=past_end,
            capacity=10,
            status="COMPLETED",
            created_by=self.admin,
        )
        booking = Booking.objects.create(user=self.student, event=past_event)
        ticket = Ticket.objects.create(booking=booking)

        call_command('process_no_shows', stdout=StringIO())

        ticket.refresh_from_db()
        self.assertEqual(ticket.status, "NO_SHOW")
        self.assertTrue(NoShowFine.objects.filter(ticket=ticket, is_paid=False).exists())

    def test_admin_can_publish_result_and_scoreboard_is_public(self):
        self.event.status = "COMPLETED"
        self.event.save(update_fields=["status"])
        self.client.force_login(self.admin)
        response = self.client.post(
            reverse('publish_match_result', args=[self.event.id]),
            {
                "team_a_name": "Tigers",
                "team_b_name": "Falcons",
                "team_a_score": "3",
                "team_b_score": "1",
                "winner": "Tigers",
                "remarks": "Final",
            },
        )
        self.assertRedirects(response, reverse('match_results'), fetch_redirect_response=False)
        self.assertTrue(MatchResult.objects.filter(event=self.event, winner="Tigers").exists())

        self.client.logout()
        scoreboard = self.client.get(reverse('match_results'))
        self.assertEqual(scoreboard.status_code, 200)
        self.assertContains(scoreboard, "Tigers")
        self.assertContains(scoreboard, "3")

    @patch('events.views.notification_worker.enqueue_email')
    def test_ticket_booking_queues_confirmation_email(self, enqueue_email):
        self.client.force_login(self.student)
        response = self.client.post(reverse('book_ticket', args=[self.event.id]))
        self.assertRedirects(response, reverse('my_tickets'), fetch_redirect_response=False)
        enqueue_email.assert_called_once()


class Engine3ConcurrencyTests(TransactionTestCase):
    def setUp(self):
        self.admin = User.objects.create_user(
            srn="ADM999", email="adm999@kle.edu", password="Password@123",
            full_name="Admin", role="SPORTS_ADMIN", is_verified=True,
        )
        self.volunteer = User.objects.create_user(
            srn="VOL999", email="vol999@kle.edu", password="Password@123",
            full_name="Volunteer", role="VOLUNTEER", is_verified=True,
        )
        self.sport = Sport.objects.create(name="Basketball")
        start = timezone.now() + timedelta(hours=3)
        self.event = schedule_event(
            sport=self.sport,
            title="Basketball Championship",
            venue="Indoor Court",
            start_at=start,
            end_at=start + timedelta(hours=1),
            capacity=2,
            created_by=self.admin,
        )
        self.users = [
            User.objects.create_user(
                srn=f"STU10{i}",
                email=f"spec10{i}@kle.edu",
                password="Password@123",
                full_name=f"Spectator {i}",
                role="STUDENT",
                is_verified=True,
            )
            for i in range(5)
        ]

    @skipUnlessDBFeature('has_select_for_update')
    def test_concurrent_bookings_never_exceed_capacity(self):
        results = []
        lock = threading.Lock()
        barrier = threading.Barrier(len(self.users))

        def attempt_booking(user):
            try:
                barrier.wait()
                book_spectator_ticket(user=user, event_id=self.event.id)
                result = "SUCCESS"
            except ValidationError:
                result = "REJECTED"
            except Exception as exc:
                result = exc
            finally:
                connections.close_all()
            with lock:
                results.append(result)

        threads = [threading.Thread(target=attempt_booking, args=(user,)) for user in self.users]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()

        self.assertEqual(results.count("SUCCESS"), 2, results)
        self.assertEqual(results.count("REJECTED"), 3, results)
        self.assertFalse(any(isinstance(result, Exception) for result in results), results)
        self.assertEqual(Booking.objects.filter(event=self.event, status="CONFIRMED").count(), 2)

    @skipUnlessDBFeature('has_select_for_update')
    def test_concurrent_qr_scans_prevent_replay(self):
        _, ticket = book_spectator_ticket(user=self.users[0], event_id=self.event.id)
        outcomes = []
        lock = threading.Lock()
        barrier = threading.Barrier(3)

        def attempt_scan():
            try:
                barrier.wait()
                result = verify_ticket_scan(
                    ticket_code=ticket.ticket_code,
                    volunteer_user=self.volunteer,
                )[0]
            except Exception as exc:
                result = exc
            finally:
                connections.close_all()
            with lock:
                outcomes.append(result)

        threads = [threading.Thread(target=attempt_scan) for _ in range(3)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()

        self.assertEqual(outcomes.count(True), 1, outcomes)
        self.assertEqual(outcomes.count(False), 2, outcomes)
        self.assertFalse(any(isinstance(result, Exception) for result in outcomes), outcomes)
