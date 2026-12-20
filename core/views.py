from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.db import IntegrityError, transaction
from accounts.models import User
from .models import Registration, AuthorityAssignment, Sport
from .forms import RegistrationForm

TEAM_AUTHORITY_ROLES = {'CAPTAIN', 'COACH', 'SPORTS_ADMIN'}


@login_required
def dashboard(request):
    return render(request, 'home.html')


@login_required
def sports_registration(request):
    if request.method == 'POST':
        form = RegistrationForm(request.POST, request.FILES)
        
        if form.is_valid():
            registration = form.save(commit=False)
            registration.user = request.user
            
            if Registration.objects.filter(user=request.user, sport=registration.sport).exists():
                form.add_error('sport', 'You are already registered for this sport.')
            else:
                try:
                    with transaction.atomic():
                        registration.save()
                except IntegrityError:
                    form.add_error('sport', 'You are already registered for this sport.')
                else:
                    return redirect('my_registrations')
    else:
        form = RegistrationForm()
        
    return render(request, 'registration.html', {'form': form})


@login_required
def my_registrations(request):
    registrations = Registration.objects.filter(user=request.user).order_by('-registered_at')
    return render(request, 'my_registrations.html', {'registrations': registrations})


@login_required
def profile(request):
    return render(request, 'profile.html')


@login_required
def manage_team(request):
    if request.user.role not in TEAM_AUTHORITY_ROLES:
        messages.error(request, "Access denied. Team management is restricted to assigned authorities.")
        return redirect('home')

    assignments = AuthorityAssignment.objects.filter(user=request.user)
    if not assignments.exists():
        messages.error(request, "Access denied. Team management is restricted to assigned authorities.")
        return redirect('home')
        
    # Fetch sports assigned to this specific authority
    managed_sports = [assignment.sport for assignment in assignments]
    
    # Fetch all students registered for those specific sports
    registrations = Registration.objects.filter(sport__in=managed_sports).order_by('sport__name', '-registered_at')
    
    return render(request, 'manage_team.html', {
        'managed_sports': managed_sports,
        'registrations': registrations
    })


@login_required
def toggle_team_status(request, reg_id):
    if request.user.role not in TEAM_AUTHORITY_ROLES:
        messages.error(request, "Access denied. Team selection is restricted to authorities.")
        return redirect('home')
    if request.method != 'POST':
        return redirect('manage_team')

    registration = get_object_or_404(Registration, id=reg_id)
    if AuthorityAssignment.objects.filter(user=request.user, sport=registration.sport).exists():
        registration.is_team_member = not registration.is_team_member
        registration.save(update_fields=['is_team_member'])
    else:
        messages.error(request, "You are not assigned to manage this sport.")

    return redirect('manage_team')


@login_required
def my_team(request):
    team_rosters = {} 
    
    if request.user.role == 'STUDENT':
        # Find sports where this specific student was selected
        my_selections = Registration.objects.filter(user=request.user, is_team_member=True)
        sports_involved = [reg.sport for reg in my_selections]
    elif request.user.role in TEAM_AUTHORITY_ROLES:
        # Find sports assigned to this captain/coach
        assignments = AuthorityAssignment.objects.filter(user=request.user)
        sports_involved = [assignment.sport for assignment in assignments]
    else:
        messages.error(request, "Access denied. Team rosters are not available for this role.")
        return redirect('home')
        
    # Build the roster of approved students for each relevant sport
    for sport in sports_involved:
        selected_members = Registration.objects.filter(sport=sport, is_team_member=True).order_by('user__srn')
        team_rosters[sport] = selected_members
        
    return render(request, 'my_team.html', {'team_rosters': team_rosters})


@login_required
def sports_admin_dashboard(request):
    # Security check: Kick out anyone who isn't a Sports Admin
    if request.user.role != 'SPORTS_ADMIN':
        messages.error(request, "Access Denied. Only Sports Authorities can access this page.")
        return redirect('home')
    
    search_query = request.GET.get('srn', '')
    users = []
    sports = Sport.objects.all().order_by('name')
    
    # Search by SRN (case-insensitive)
    if search_query:
        users = User.objects.filter(srn__icontains=search_query)
        
    # Handle Form Submissions
    if request.method == 'POST':
        action = request.POST.get('action')
        
        # --- ACTION 1: Add a New Sport ---
        if action == 'add_sport':
            sport_name = request.POST.get('sport_name')
            if sport_name:
                # Creates the sport if it doesn't already exist to prevent duplicates
                Sport.objects.get_or_create(name=sport_name.strip())
                messages.success(request, f"Sport '{sport_name}' added successfully!")
            return redirect(f"{request.path}?srn={search_query}")
            
        # --- ACTION 2: Assign a Role ---
        elif action == 'assign_role':
            user_id = request.POST.get('user_id')
            new_role = request.POST.get('new_role')
            sport_id = request.POST.get('sport_id')
            
            target_user = get_object_or_404(User, id=user_id)

            valid_roles = {role for role, _ in User.ROLE_CHOICES}
            if new_role not in valid_roles:
                messages.error(request, "Select a valid role.")
                return redirect(f"{request.path}?srn={search_query}")

            if new_role in ['CAPTAIN', 'COACH'] and not sport_id:
                messages.error(request, f"You must select a sport when assigning a {new_role}.")
                return redirect(f"{request.path}?srn={search_query}")

            sport = get_object_or_404(Sport, id=sport_id) if new_role in ['CAPTAIN', 'COACH'] else None
            with transaction.atomic():
                target_user.role = new_role
                target_user.save(update_fields=['role'])
                AuthorityAssignment.objects.filter(user=target_user).delete()
                if sport:
                    AuthorityAssignment.objects.create(user=target_user, sport=sport)

            if sport:
                messages.success(request, f"Successfully assigned {target_user.srn} as {new_role} for {sport.name}.")
            else:
                messages.success(request, f"Successfully updated {target_user.srn} to {new_role}.")
                
            return redirect(f"{request.path}?srn={search_query}") 
        
    return render(request, 'core/admin_dashboard.html', {
        'users': users, 
        'search_query': search_query,
        'sports': sports 
    })