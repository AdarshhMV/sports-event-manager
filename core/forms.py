from django import forms
from .models import Registration

class RegistrationForm(forms.ModelForm):
    branch = forms.ChoiceField(
        choices=[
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
        widget=forms.Select(attrs={'class': 'custom-select'}),
    )

    class Meta:
        model = Registration
        # Removed 'is_team_member' so students cannot select themselves
        fields = ['sport', 'branch', 'year', 'past_experience', 'certificates']
        
        widgets = {
            'sport': forms.Select(attrs={'class': 'custom-select'}),
            'year': forms.Select(attrs={'class': 'custom-select'}),
            'past_experience': forms.Textarea(attrs={
                'rows': 3, 
                'placeholder': 'Briefly describe your past experience (if any)...'
            }),
            'certificates': forms.FileInput(attrs={'class': 'custom-file'}),
        }