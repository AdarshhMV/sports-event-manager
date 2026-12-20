import re
from unittest.mock import patch

from django.test import TestCase
from django.urls import reverse

from .models import User


class AccountFlowTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            srn="01FE22BCS001",
            email="student@kle.edu",
            password="Unique-Password-123!",
            full_name="Test Student",
        )

    def test_unverified_user_cannot_log_in(self):
        response = self.client.post(
            reverse('login'),
            {'srn': self.user.srn, 'password': 'Unique-Password-123!'},
        )
        self.assertRedirects(response, reverse('verify_otp'), fetch_redirect_response=False)
        self.assertNotIn('_auth_user_id', self.client.session)
        self.assertEqual(self.client.session['verification_srn'], self.user.srn)

    def test_verified_user_can_log_in(self):
        self.user.is_verified = True
        self.user.save(update_fields=['is_verified'])
        response = self.client.post(
            reverse('login'),
            {'srn': self.user.srn, 'password': 'Unique-Password-123!'},
        )
        self.assertRedirects(response, reverse('home'), fetch_redirect_response=False)
        self.assertIn('_auth_user_id', self.client.session)

    @patch('accounts.views.notification_worker.enqueue_email')
    def test_signup_generates_six_digit_otp_and_enqueues_email(self, enqueue_email):
        response = self.client.post(
            reverse('signup'),
            {
                'full_name': 'New Student',
                'srn': '01FE22BCS002',
                'email': 'newstudent@kle.edu',
                'password': 'Unique-Password-456!',
            },
        )
        self.assertRedirects(response, reverse('verify_otp'), fetch_redirect_response=False)
        user = User.objects.get(srn='01FE22BCS002')
        self.assertRegex(user.otp_code, re.compile(r'^\d{6}$'))
        self.assertFalse(user.is_verified)
        enqueue_email.assert_called_once()

    def test_signup_rejects_a_password_that_fails_configured_validators(self):
        response = self.client.post(
            reverse('signup'),
            {
                'full_name': 'New Student',
                'srn': '01FE22BCS003',
                'email': 'newstudent3@kle.edu',
                'password': 'password',
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertFalse(User.objects.filter(srn='01FE22BCS003').exists())

    def test_otp_is_cleared_after_verification_and_cannot_be_reused(self):
        self.user.otp_code = '123456'
        self.user.save(update_fields=['otp_code'])
        session = self.client.session
        session['verification_srn'] = self.user.srn
        session.save()

        response = self.client.post(reverse('verify_otp'), {'otp': '123456'})
        self.assertRedirects(response, reverse('login'), fetch_redirect_response=False)
        self.user.refresh_from_db()
        self.assertTrue(self.user.is_verified)
        self.assertEqual(self.user.otp_code, '')

        reused = self.client.post(reverse('verify_otp'), {'otp': '123456'})
        self.assertRedirects(reused, reverse('signup'), fetch_redirect_response=False)
