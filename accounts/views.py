import secrets
from django.shortcuts import render, redirect
from django.contrib.auth import authenticate, login, logout
from django.contrib import messages
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.views.decorators.http import require_POST
from core.notifications import notification_worker
from .models import User


def login_view(request):
    if request.method == 'POST':
        srn = request.POST.get('srn')
        password = request.POST.get('password')

        user = authenticate(
            request,
            srn=srn,
            password=password
        )

        if user is not None:
            if not user.is_verified:
                request.session['verification_srn'] = user.srn
                messages.error(request, 'Account not verified. Please complete OTP verification first.')
                return redirect('verify_otp')
            login(request, user)
            return redirect('home')

        messages.error(request, 'Invalid SRN or password.')
        return render(request, 'accounts/login.html', {'public_view': True})

    return render(request, 'accounts/login.html', {'public_view': True})


def signup_view(request):
    if request.method == 'POST':
        full_name = request.POST.get('full_name')
        srn = request.POST.get('srn', '').strip()
        email = request.POST.get('email', '').strip()
        password = request.POST.get('password')
        full_name = full_name.strip() if full_name else ''

        if not all((full_name, srn, email, password)):
            messages.error(request, "All fields are required.")
            return render(request, 'accounts/signup.html', {'public_view': True})

        if User.objects.filter(srn=srn).exists():
            messages.error(request, 'An account with this SRN already exists.')
            return render(request, 'accounts/signup.html', {'public_view': True})

        if User.objects.filter(email=email).exists():
            messages.error(request, 'An account with this email already exists.')
            return render(request, 'accounts/signup.html', {'public_view': True})

        try:
            validate_password(password, user=User(srn=srn, email=email, full_name=full_name))
        except ValidationError as exc:
            for error in exc.messages:
                messages.error(request, error)
            return render(request, 'accounts/signup.html', {'public_view': True})

        # Generate the OTP before saving so the unverified state is complete.
        otp_code = f"{secrets.randbelow(900000) + 100000}"
        try:
            with transaction.atomic():
                User.objects.create_user(
                    srn=srn,
                    email=email,
                    password=password,
                    full_name=full_name,
                    role='STUDENT',
                    otp_code=otp_code,
                    is_verified=False,
                )
        except IntegrityError:
            if User.objects.filter(srn=srn).exists():
                messages.error(request, 'An account with this SRN already exists.')
            elif User.objects.filter(email=email).exists():
                messages.error(request, 'An account with this email already exists.')
            else:
                raise
            return render(request, 'accounts/signup.html', {'public_view': True})

        # 4. Enqueue verification email into the async FIFO + Mutex worker
        notification_worker.enqueue_email(
            subject='Verify Your Account',
            message=f'Hello {full_name},\n\nYour verification code is: {otp_code}',
            recipient_email=email,
        )

        # 5. Save the SRN in the session to use in the verify view
        request.session['verification_srn'] = srn

        return redirect('verify_otp')

    return render(request, 'accounts/signup.html', {'public_view': True})


def verify_otp_view(request):
    srn = request.session.get('verification_srn')

    if not srn:
        return redirect('signup')

    if request.method == 'POST':
        entered_otp = request.POST.get('otp')

        try:
            with transaction.atomic():
                user = User.objects.select_for_update().get(srn=srn)
                is_valid = bool(user.otp_code and entered_otp) and secrets.compare_digest(
                    user.otp_code,
                    entered_otp,
                )
                if is_valid:
                    user.is_verified = True
                    user.otp_code = ''
                    user.save(update_fields=['is_verified', 'otp_code'])
        except User.DoesNotExist:
            return redirect('signup')

        if is_valid:
            del request.session['verification_srn']
            messages.success(request, 'Account verified! You can now log in.')
            return redirect('login')

        messages.error(request, 'Invalid verification code. Please try again.')
        return render(request, 'accounts/verify_otp.html', {'public_view': True})

    return render(request, 'accounts/verify_otp.html', {'public_view': True})


@require_POST
def logout_view(request):
    logout(request)
    return redirect('login')