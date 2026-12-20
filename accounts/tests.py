from django.contrib.messages import get_messages
from django.test import TestCase
from django.urls import reverse

from .models import User


class LoginAndOTPVerificationTests(TestCase):
    def setUp(self):
        self.login_url = reverse('login')
        self.verify_otp_url = reverse('verify_otp')
        self.home_url = reverse('home')
        self.password = 'StrongPass!123'

        self.verified_user = User.objects.create_user(
            srn='01FE22BCS001',
            email='verified@kletech.ac.in',
            password=self.password,
            full_name='Verified Student',
            is_verified=True,
        )

        self.unverified_user = User.objects.create_user(
            srn='01FE22BCS002',
            email='unverified@kletech.ac.in',
            password=self.password,
            full_name='Unverified Student',
            otp_code='123456',
            is_verified=False,
        )

        self.superuser = User.objects.create_superuser(
            srn='01FE22ADMIN01',
            email='admin@kletech.ac.in',
            password=self.password,
            full_name='Sports Admin',
            is_verified=False,
        )

    def _set_verification_session(self, srn):
        session = self.client.session
        session['verification_srn'] = srn
        session.save()

    def test_01_verified_user_can_login_with_correct_credentials(self):
        response = self.client.post(self.login_url, {
            'srn': self.verified_user.srn,
            'password': self.password,
        })

        self.assertRedirects(response, self.home_url)
        self.assertEqual(
            self.client.session.get('_auth_user_id'),
            str(self.verified_user.pk),
        )

    def test_02_unverified_user_cannot_login_with_correct_password(self):
        response = self.client.post(self.login_url, {
            'srn': self.unverified_user.srn,
            'password': self.password,
        })

        self.assertEqual(response.status_code, 302)
        self.assertNotEqual(response.url, self.home_url)

    def test_03_unverified_user_is_redirected_to_otp_verification_page(self):
        response = self.client.post(self.login_url, {
            'srn': self.unverified_user.srn,
            'password': self.password,
        })

        self.assertRedirects(response, self.verify_otp_url)
        messages = [str(m) for m in get_messages(response.wsgi_request)]
        self.assertIn(
            'Please verify your account using the OTP before logging in.',
            messages,
        )

    def test_04_verification_srn_is_stored_in_session_for_unverified_user(self):
        self.client.post(self.login_url, {
            'srn': self.unverified_user.srn,
            'password': self.password,
        })

        self.assertEqual(
            self.client.session.get('verification_srn'),
            self.unverified_user.srn,
        )

    def test_05_unverified_user_does_not_receive_authenticated_session(self):
        self.client.post(self.login_url, {
            'srn': self.unverified_user.srn,
            'password': self.password,
        })

        self.assertNotIn('_auth_user_id', self.client.session)

    def test_06_invalid_otp_is_rejected(self):
        self._set_verification_session(self.unverified_user.srn)

        response = self.client.post(self.verify_otp_url, {'otp': '999999'})

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, 'accounts/verify_otp.html')
        self.unverified_user.refresh_from_db()
        self.assertFalse(self.unverified_user.is_verified)
        self.assertEqual(self.unverified_user.otp_code, '123456')
        messages = [str(m) for m in get_messages(response.wsgi_request)]
        self.assertIn('Invalid verification code. Please try again.', messages)

    def test_07_valid_otp_verifies_account(self):
        self._set_verification_session(self.unverified_user.srn)

        response = self.client.post(self.verify_otp_url, {'otp': '123456'})

        self.assertRedirects(response, self.login_url)
        self.unverified_user.refresh_from_db()
        self.assertTrue(self.unverified_user.is_verified)
        self.assertNotIn('verification_srn', self.client.session)
        messages = [str(m) for m in get_messages(response.wsgi_request)]
        self.assertIn('Account verified! You can now log in.', messages)

    def test_08_otp_is_cleared_after_successful_verification(self):
        self._set_verification_session(self.unverified_user.srn)

        self.client.post(self.verify_otp_url, {'otp': '123456'})

        self.unverified_user.refresh_from_db()
        self.assertIsNone(self.unverified_user.otp_code)

    def test_09_empty_otp_input_is_rejected(self):
        self._set_verification_session(self.unverified_user.srn)

        # Case A: user has a pending OTP and submits blank input
        response = self.client.post(self.verify_otp_url, {'otp': ''})
        self.assertEqual(response.status_code, 200)
        self.unverified_user.refresh_from_db()
        self.assertFalse(self.unverified_user.is_verified)

        # Case B: stored OTP is empty string ('') and user submits blank input
        self.unverified_user.otp_code = ''
        self.unverified_user.save()
        response = self.client.post(self.verify_otp_url, {'otp': '   '})
        self.assertEqual(response.status_code, 200)
        self.unverified_user.refresh_from_db()
        self.assertFalse(self.unverified_user.is_verified)

        # Case C: stored OTP is None and user submits blank input
        self.unverified_user.otp_code = None
        self.unverified_user.save()
        response = self.client.post(self.verify_otp_url, {'otp': ''})
        self.assertEqual(response.status_code, 200)
        self.unverified_user.refresh_from_db()
        self.assertFalse(self.unverified_user.is_verified)

    def test_10_superuser_can_login_without_otp_verification(self):
        self.assertFalse(self.superuser.is_verified)

        response = self.client.post(self.login_url, {
            'srn': self.superuser.srn,
            'password': self.password,
        })

        self.assertRedirects(response, self.home_url)
        self.assertEqual(
            self.client.session.get('_auth_user_id'),
            str(self.superuser.pk),
        )
