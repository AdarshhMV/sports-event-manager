from django.contrib import admin
from django.urls import path
from django.urls import path, include
# Added sports_admin_dashboard to this import list
from core.views import dashboard, sports_registration, my_registrations, profile, manage_team, toggle_team_status, my_team, sports_admin_dashboard

from accounts.views import login_view, signup_view, logout_view, verify_otp_view

urlpatterns = [
    path('admin/', admin.site.urls),
    path('', dashboard, name='home'),
    path('register/', sports_registration, name='sports_registration'),
    path('my-registrations/', my_registrations, name='my_registrations'),
    path('profile/', profile, name='profile'),
    path('manage-team/', manage_team, name='manage_team'),
    path('toggle-status/<int:reg_id>/', toggle_team_status, name='toggle_team_status'),
    path('my-team/', my_team, name='my_team'),
    
    # Auth routes
    path('login/', login_view, name='login'),
    path('signup/', signup_view, name='signup'),
    path('logout/', logout_view, name='logout'),
    path('', include('events.urls')),
    # OTP route
    path('verify-otp/', verify_otp_view, name='verify_otp'),
    
    # Admin Dashboard route
    path('admin-dashboard/', sports_admin_dashboard, name='sports_admin_dashboard'),
]