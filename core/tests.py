from django import forms
from django.test import SimpleTestCase
from .forms import RegistrationForm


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
