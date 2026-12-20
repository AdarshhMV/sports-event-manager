import hmac
import secrets
from django.shortcuts import render, redirect
from django.contrib.auth import authenticate, login, logout
from django.core.mail import send_mail
from django.contrib import messages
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
            if not user.is_verified and not user.is_superuser:
                request.session['verification_srn'] = user.srn
                messages.error(request, 'Please verify your account using the OTP before logging in.')
                return redirect('verify_otp')

            login(request, user)
            return redirect('home')

        # Use messages framework so it renders in the HTML template alert block
        messages.error(request, 'Invalid SRN or password.')
        return render(request, 'accounts/login.html', {'public_view': True})

    return render(request, 'accounts/login.html', {'public_view': True})


def signup_view(request):
    if request.method == 'POST':
        full_name = request.POST.get('full_name')  
        srn = request.POST.get('srn')
        email = request.POST.get('email')
        password = request.POST.get('password')

        if User.objects.filter(srn=srn).exists():
            messages.error(request, 'An account with this SRN already exists.')
            return render(request, 'accounts/signup.html', {'public_view': True})

        if User.objects.filter(email=email).exists():
            messages.error(request, 'An account with this email already exists.')
            return render(request, 'accounts/signup.html', {'public_view': True})

        # 1. Create the user, hardcoding the role to STUDENT
        user = User.objects.create_user(
            srn=srn,
            email=email,
            password=password,
            full_name=full_name,
        )
        user.role = 'STUDENT'

        # 2. Generate a secure 6-digit OTP
        otp_code = f"{secrets.randbelow(1_000_000):06d}"

        # 3. Save OTP and set verification status
        user.otp_code = otp_code
        user.is_verified = False
        user.save()

        # 4. Print the email to the console
        subject = 'Verify Your Account'
        message = f'Hello {full_name},\n\nYour verification code is: {otp_code}'
        from_email = 'noreply@yourproject.com'
        recipient_list = [email]
        
        send_mail(subject, message, from_email, recipient_list)

        # 5. Save the SRN in the session to use in the verify view
        request.session['verification_srn'] = srn

        return redirect('verify_otp')

    return render(request, 'accounts/signup.html', {'public_view': True})


def verify_otp_view(request):
    # Retrieve the SRN from the session
    srn = request.session.get('verification_srn')
    
    if not srn:
        return redirect('signup')

    if request.method == 'POST':
        entered_otp = (request.POST.get('otp') or '').strip()
        
        try:
            user = User.objects.get(srn=srn)
            
            # Check that both OTPs are non-empty and compare securely
            if user.otp_code and entered_otp and hmac.compare_digest(user.otp_code, entered_otp):
                user.is_verified = True
                user.otp_code = None  # Clear the OTP code
                user.save()
                
                # Clean up session
                if 'verification_srn' in request.session:
                    del request.session['verification_srn']
                    
                messages.success(request, 'Account verified! You can now log in.')
                return redirect('login')
            else:
                messages.error(request, 'Invalid verification code. Please try again.')
                return render(request, 'accounts/verify_otp.html', {'public_view': True})
                
        except User.DoesNotExist:
            return redirect('signup')

    return render(request, 'accounts/verify_otp.html', {'public_view': True})


def logout_view(request):
    logout(request)
    return redirect('login')