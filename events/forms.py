from django import forms

from .models import MatchResult


class MatchResultForm(forms.ModelForm):
    class Meta:
        model = MatchResult
        fields = (
            'team_a_name',
            'team_b_name',
            'team_a_score',
            'team_b_score',
            'winner',
            'remarks',
        )

    def clean(self):
        cleaned_data = super().clean()
        team_a = cleaned_data.get('team_a_name', '').strip()
        team_b = cleaned_data.get('team_b_name', '').strip()
        winner = cleaned_data.get('winner', '').strip()

        if team_a and team_b and team_a.casefold() == team_b.casefold():
            self.add_error('team_b_name', "Team names must be different.")
        if winner and winner.casefold() not in {
            team_a.casefold(),
            team_b.casefold(),
            'draw',
        }:
            self.add_error('winner', "Winner must match a team name or be 'Draw'.")
        return cleaned_data
