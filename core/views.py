from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from accounts.models import User
from .models import Registration, AuthorityAssignment, Sport
from .forms import RegistrationForm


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
                registration.save()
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
    # Security check: Kick out regular students
    if request.user.role == 'STUDENT':
        return redirect('home')
        
    # Fetch sports assigned to this specific authority
    assignments = AuthorityAssignment.objects.filter(user=request.user)
    managed_sports = [assignment.sport for assignment in assignments]
    
    # Fetch all students registered for those specific sports
    registrations = Registration.objects.filter(sport__in=managed_sports).order_by('sport__name', '-registered_at')
    
    return render(request, 'manage_team.html', {
        'managed_sports': managed_sports,
        'registrations': registrations
    })


@login_required
def toggle_team_status(request, reg_id):
    if request.method == 'POST' and request.user.role != 'STUDENT':
        # Find the specific registration
        registration = get_object_or_404(Registration, id=reg_id)
        
        # Verify this captain is actually assigned to this sport
        if AuthorityAssignment.objects.filter(user=request.user, sport=registration.sport).exists():
            # Flip the status and save
            registration.is_team_member = not registration.is_team_member
            registration.save()
            
    return redirect('manage_team')


@login_required
def my_team(request):
    team_rosters = {} 
    
    if request.user.role == 'STUDENT':
        # Find sports where this specific student was selected
        my_selections = Registration.objects.filter(user=request.user, is_team_member=True)
        sports_involved = [reg.sport for reg in my_selections]
    else:
        # Find sports assigned to this captain/coach
        assignments = AuthorityAssignment.objects.filter(user=request.user)
        sports_involved = [assignment.sport for assignment in assignments]
        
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
            
            # Backend Validation: Prevent assigning Captain/Coach without a sport
            if new_role in ['CAPTAIN', 'COACH'] and not sport_id:
                messages.error(request, f"You must select a sport when assigning a {new_role}.")
                return redirect(f"{request.path}?srn={search_query}")
                
            target_user.role = new_role
            target_user.save()
            
            # If demoted to student, remove all sports authority assignments
            if new_role == 'STUDENT':
                AuthorityAssignment.objects.filter(user=target_user).delete()
                messages.success(request, f"Successfully updated {target_user.srn} to STUDENT.")
                
            # If promoted to Captain/Coach, link them to the specific sport
            elif new_role in ['CAPTAIN', 'COACH'] and sport_id:
                sport = get_object_or_404(Sport, id=sport_id)
                
                # Clear any previous assignments so they don't hold conflicting roles
                AuthorityAssignment.objects.filter(user=target_user).delete()
                AuthorityAssignment.objects.create(user=target_user, sport=sport)
                
                messages.success(request, f"Successfully assigned {target_user.srn} as {new_role} for {sport.name}.")
                
            else:
                messages.success(request, f"Successfully updated {target_user.srn} to {new_role}.")
                
            return redirect(f"{request.path}?srn={search_query}") 
        
    return render(request, 'core/admin_dashboard.html', {
        'users': users, 
        'search_query': search_query,
        'sports': sports 
    })