from django import forms
from django.test import SimpleTestCase, TestCase
from django.urls import reverse
from unittest.mock import patch

from .notifications import EmailJob, NotificationQueueWorker
from .forms import RegistrationForm
from accounts.models import User
from .models import AuthorityAssignment, Registration, Sport


class RegistrationFormBranchTests(SimpleTestCase):
	def test_branch_is_a_select_with_the_allowed_choices(self):
		field = RegistrationForm.base_fields['branch']

		self.assertIsInstance(field.widget, forms.Select)
		self.assertEqual(
			list(field.choices),
			[
				('', 'Select branch'),
				('cs', 'Computer Science'),
				('cs_ai', 'Computer Science and Artificial Intelligence'),
				('ece', 'Electronics and Communication Engineering'),
				('mech', 'Mechanical Engineering'),
				('civil', 'Civil Engineering'),
				('arch', 'Architecture'),
				('eee', 'Electrical and Electronics Engineering'),
				('vlsi', 'Very Large Scale Integration'),
				('bba', 'Bachelor of Business Administration'),
				('bca', 'Bachelor of Computer Applications'),
				('bfad', 'Bachelor of Fashion Designing'),
			],
		)

	def test_branch_rejects_values_outside_the_choice_list(self):
		field = RegistrationForm.base_fields['branch']

		with self.assertRaises(forms.ValidationError):
			field.clean('computer science')


class NotificationWorkerTests(SimpleTestCase):
	@patch('core.notifications.time.sleep')
	@patch('core.notifications.send_mail', side_effect=OSError("mail service unavailable"))
	def test_delivery_retries_three_times_then_logs_terminal_failure(self, send_mail, _sleep):
		worker = NotificationQueueWorker()
		job = EmailJob(
			subject="Test",
			message="Test message",
			recipient_email="student@kle.edu",
		)

		worker._deliver_with_retry(job)

		self.assertEqual(send_mail.call_count, 3)
		self.assertEqual(job.attempts, 3)


class RegistrationWorkflowTests(TestCase):
	def setUp(self):
		self.student = User.objects.create_user(
			srn="STU200",
			email="student200@kle.edu",
			password="Unique-Password-123!",
			full_name="Student",
			is_verified=True,
		)
		self.captain = User.objects.create_user(
			srn="CAP200",
			email="captain200@kle.edu",
			password="Unique-Password-123!",
			full_name="Captain",
			role="CAPTAIN",
			is_verified=True,
		)
		self.unassigned_coach = User.objects.create_user(
			srn="COA200",
			email="coach200@kle.edu",
			password="Unique-Password-123!",
			full_name="Coach",
			role="COACH",
			is_verified=True,
		)
		self.sport = Sport.objects.create(name="Volleyball")

	def test_registration_duplicate_is_rejected(self):
		self.client.force_login(self.student)
		data = {
			'sport': self.sport.id,
			'branch': 'cs',
			'year': '1',
			'past_experience': 'College level',
		}
		first = self.client.post(reverse('sports_registration'), data)
		self.assertRedirects(first, reverse('my_registrations'), fetch_redirect_response=False)
		second = self.client.post(reverse('sports_registration'), data)
		self.assertEqual(second.status_code, 200)
		self.assertEqual(Registration.objects.filter(user=self.student, sport=self.sport).count(), 1)

	def test_only_assigned_non_student_authority_can_toggle_team_members(self):
		registration = Registration.objects.create(
			user=self.student,
			sport=self.sport,
			branch="cs",
			year="1",
		)
		AuthorityAssignment.objects.create(user=self.captain, sport=self.sport)

		self.client.force_login(self.unassigned_coach)
		self.client.post(reverse('toggle_team_status', args=[registration.id]))
		registration.refresh_from_db()
		self.assertFalse(registration.is_team_member)

		self.client.force_login(self.captain)
		self.client.post(reverse('toggle_team_status', args=[registration.id]))
		registration.refresh_from_db()
		self.assertTrue(registration.is_team_member)
		self.assertContains(self.client.get(reverse('my_team')), self.student.full_name)

		self.client.force_login(self.unassigned_coach)
		self.assertRedirects(
			self.client.get(reverse('manage_team')),
			reverse('home'),
			fetch_redirect_response=False,
		)
