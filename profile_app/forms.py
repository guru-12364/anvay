from django import forms
from django.core.exceptions import ValidationError

from .models import Admin, Customer, GENDER_CHOICES, Gardener
from .validators import (
    validate_address,
    validate_business_name,
    validate_gst_number,
    validate_login_id,
    validate_password_strength,
    validate_person_name,
    validate_phone_number,
)


class _StrictAccountValidationMixin:
    """Shared strict field validators and uniqueness checks across registration and profile forms."""

    role_prefix = ''

    def _clean_prefixed_name(self, field_name: str, label: str) -> str:
        return validate_person_name(self.cleaned_data.get(field_name, ''), label)

    def _clean_prefixed_login_id(self, field_name: str) -> str:
        val = validate_login_id(self.cleaned_data.get(field_name, ''))
        qs = self._meta.model.objects.filter(**{f'{field_name}__iexact': val})
        if self.instance and self.instance.pk:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise ValidationError('This Login ID is already taken. Please choose another.')
        return val

    def _clean_prefixed_email(self, field_name: str) -> str:
        val = (self.cleaned_data.get(field_name) or '').strip().lower()
        if not val or len(val) > 25:
            raise ValidationError('Email must be a valid email address up to 25 characters.')
        qs = self._meta.model.objects.filter(**{f'{field_name}__iexact': val})
        if self.instance and self.instance.pk:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise ValidationError('An account with this email already exists.')
        return val

    def _clean_prefixed_phone(self, field_name: str) -> str:
        return validate_phone_number(self.cleaned_data.get(field_name, ''))

    def _clean_prefixed_addrs(self, field_name: str, label: str) -> str:
        return validate_address(self.cleaned_data.get(field_name, ''), label)


class LoginForm(forms.Form):
    role = forms.ChoiceField(
        choices=[('Customer', 'Customer'), ('Gardener', 'Gardener'), ('Admin', 'Admin')],
        widget=forms.Select(attrs={'class': 'form-select', 'required': True}),
    )
    login_id = forms.CharField(
        min_length=3,
        max_length=25,
        widget=forms.TextInput(
            attrs={
                'class': 'form-control',
                'placeholder': 'Enter login ID',
                'minlength': '3',
                'maxlength': '25',
                'pattern': '[A-Za-z0-9_.-]{3,25}',
                'title': '3-25 chars: letters, digits, _, ., - (no spaces)',
                'required': True,
            }
        ),
    )
    password = forms.CharField(
        min_length=4,
        max_length=64,
        widget=forms.PasswordInput(
            attrs={
                'class': 'form-control',
                'placeholder': 'Enter password',
                'minlength': '4',
                'maxlength': '64',
                'required': True,
            }
        ),
    )

    def clean_login_id(self):
        return validate_login_id(self.cleaned_data.get('login_id', ''))


def _strict_password_widgets():
    password = forms.CharField(
        min_length=6,
        max_length=64,
        widget=forms.PasswordInput(
            attrs={
                'class': 'form-control',
                'placeholder': 'Min 6 chars (letter + number)',
                'minlength': '6',
                'maxlength': '64',
                'pattern': '(?=.*[A-Za-z])(?=.*\\d)\\S{6,64}',
                'title': '6-64 characters with at least 1 letter and 1 number, no spaces',
                'required': True,
            }
        ),
    )
    confirm_password = forms.CharField(
        min_length=6,
        max_length=64,
        widget=forms.PasswordInput(
            attrs={
                'class': 'form-control',
                'placeholder': 'Re-enter password',
                'minlength': '6',
                'maxlength': '64',
                'required': True,
            }
        ),
    )
    return password, confirm_password


class CustomerProfileForm(_StrictAccountValidationMixin, forms.ModelForm):
    class Meta:
        model = Customer
        fields = ['c_name', 'c_login_id', 'c_gender', 'c_email', 'c_phone', 'c_addrs']
        widgets = {
            'c_name': forms.TextInput(attrs={
                'class': 'form-control', 'minlength': 2, 'maxlength': 25,
                'pattern': "[A-Za-z][A-Za-z\\s.'-]{1,24}",
                'title': '2-25 letters (spaces, dots, hyphens allowed)', 'required': True,
            }),
            'c_login_id': forms.TextInput(attrs={
                'class': 'form-control', 'minlength': 3, 'maxlength': 25,
                'pattern': '[A-Za-z0-9_.-]{3,25}',
                'title': '3-25 chars: letters, digits, _, ., - (no spaces)', 'required': True,
            }),
            'c_gender': forms.Select(choices=GENDER_CHOICES, attrs={'class': 'form-select', 'required': True}),
            'c_email': forms.EmailInput(attrs={
                'class': 'form-control', 'maxlength': 25, 'placeholder': 'you@example.com', 'required': True,
            }),
            'c_phone': forms.TextInput(attrs={
                'class': 'form-control', 'type': 'tel', 'maxlength': 13,
                'pattern': '(?:\\+?91)?[6-9]\\d{9}', 'placeholder': '9876543210 or +919876543210',
                'title': 'Valid 10-digit Indian mobile number starting with 6-9 (optional +91)', 'required': True,
            }),
            'c_addrs': forms.Textarea(attrs={
                'class': 'form-control', 'rows': 2, 'minlength': 5, 'maxlength': 100,
                'placeholder': 'House/Flat, Street, City (5-100 chars)', 'required': True,
            }),
        }

    def clean_c_name(self):
        return self._clean_prefixed_name('c_name', 'Customer name')

    def clean_c_login_id(self):
        return self._clean_prefixed_login_id('c_login_id')

    def clean_c_email(self):
        return self._clean_prefixed_email('c_email')

    def clean_c_phone(self):
        return self._clean_prefixed_phone('c_phone')

    def clean_c_addrs(self):
        return self._clean_prefixed_addrs('c_addrs', 'Delivery address')


class CustomerRegistrationForm(CustomerProfileForm):
    password, confirm_password = _strict_password_widgets()

    class Meta(CustomerProfileForm.Meta):
        fields = CustomerProfileForm.Meta.fields

    def clean_password(self):
        return validate_password_strength(self.cleaned_data.get('password', ''))

    def clean(self):
        cleaned = super().clean()
        if cleaned.get('password') and cleaned.get('password') != cleaned.get('confirm_password'):
            self.add_error('confirm_password', 'Passwords do not match.')
        return cleaned


class GardenerProfileForm(_StrictAccountValidationMixin, forms.ModelForm):
    class Meta:
        model = Gardener
        fields = [
            'g_name', 'g_login_id', 'g_gender', 'g_business_name', 'g_gst_no', 'g_email', 'g_phone', 'g_addrs',
        ]
        widgets = {
            'g_name': forms.TextInput(attrs={
                'class': 'form-control', 'minlength': 2, 'maxlength': 25,
                'pattern': "[A-Za-z][A-Za-z\\s.'-]{1,24}",
                'title': '2-25 letters (spaces, dots, hyphens allowed)', 'required': True,
            }),
            'g_login_id': forms.TextInput(attrs={
                'class': 'form-control', 'minlength': 3, 'maxlength': 25,
                'pattern': '[A-Za-z0-9_.-]{3,25}',
                'title': '3-25 chars: letters, digits, _, ., - (no spaces)', 'required': True,
            }),
            'g_gender': forms.Select(choices=GENDER_CHOICES, attrs={'class': 'form-select', 'required': True}),
            'g_business_name': forms.TextInput(attrs={
                'class': 'form-control', 'minlength': 3, 'maxlength': 25,
                'pattern': "[A-Za-z0-9][A-Za-z0-9\\s&.'-]{2,24}",
                'title': '3-25 chars nursery/business name', 'required': True,
            }),
            'g_gst_no': forms.TextInput(attrs={
                'class': 'form-control text-uppercase', 'maxlength': 15,
                'pattern': '[0-9]{2}[A-Za-z]{5}[0-9]{4}[A-Za-z][1-9A-Za-z][Zz][0-9A-Za-z]',
                'placeholder': 'Optional 15-char GSTIN (e.g. 29ABCDE1234F1Z5)',
                'title': '15-character GSTIN (leave blank if unregistered)',
            }),
            'g_email': forms.EmailInput(attrs={
                'class': 'form-control', 'maxlength': 25, 'placeholder': 'nursery@example.com', 'required': True,
            }),
            'g_phone': forms.TextInput(attrs={
                'class': 'form-control', 'type': 'tel', 'maxlength': 13,
                'pattern': '(?:\\+?91)?[6-9]\\d{9}', 'placeholder': '9876543210 or +919876543210',
                'title': 'Valid 10-digit Indian mobile number starting with 6-9 (optional +91)', 'required': True,
            }),
            'g_addrs': forms.Textarea(attrs={
                'class': 'form-control', 'rows': 2, 'minlength': 5, 'maxlength': 100,
                'placeholder': 'Nursery Street, City (5-100 chars)', 'required': True,
            }),
        }

    def clean_g_name(self):
        return self._clean_prefixed_name('g_name', 'Gardener name')

    def clean_g_login_id(self):
        return self._clean_prefixed_login_id('g_login_id')

    def clean_g_business_name(self):
        return validate_business_name(self.cleaned_data.get('g_business_name', ''))

    def clean_g_gst_no(self):
        val = validate_gst_number(self.cleaned_data.get('g_gst_no'))
        if val:
            qs = Gardener.objects.filter(g_gst_no__iexact=val)
            if self.instance and self.instance.pk:
                qs = qs.exclude(pk=self.instance.pk)
            if qs.exists():
                raise ValidationError('This GSTIN is already registered with another nursery.')
        return val

    def clean_g_email(self):
        return self._clean_prefixed_email('g_email')

    def clean_g_phone(self):
        return self._clean_prefixed_phone('g_phone')

    def clean_g_addrs(self):
        return self._clean_prefixed_addrs('g_addrs', 'Business address')


class GardenerRegistrationForm(GardenerProfileForm):
    password, confirm_password = _strict_password_widgets()

    class Meta(GardenerProfileForm.Meta):
        fields = GardenerProfileForm.Meta.fields

    def clean_password(self):
        return validate_password_strength(self.cleaned_data.get('password', ''))

    def clean(self):
        cleaned = super().clean()
        if cleaned.get('password') and cleaned.get('password') != cleaned.get('confirm_password'):
            self.add_error('confirm_password', 'Passwords do not match.')
        return cleaned


class AdminProfileForm(_StrictAccountValidationMixin, forms.ModelForm):
    class Meta:
        model = Admin
        fields = ['a_name', 'a_login_id', 'a_gender', 'a_email', 'a_phone', 'a_addrs']
        widgets = {
            'a_name': forms.TextInput(attrs={
                'class': 'form-control', 'minlength': 2, 'maxlength': 25,
                'pattern': "[A-Za-z][A-Za-z\\s.'-]{1,24}", 'required': True,
            }),
            'a_login_id': forms.TextInput(attrs={
                'class': 'form-control', 'minlength': 3, 'maxlength': 25,
                'pattern': '[A-Za-z0-9_.-]{3,25}', 'required': True,
            }),
            'a_gender': forms.Select(choices=GENDER_CHOICES, attrs={'class': 'form-select', 'required': True}),
            'a_email': forms.EmailInput(attrs={'class': 'form-control', 'maxlength': 25, 'required': True}),
            'a_phone': forms.TextInput(attrs={
                'class': 'form-control', 'type': 'tel', 'maxlength': 13,
                'pattern': '(?:\\+?91)?[6-9]\\d{9}', 'required': True,
            }),
            'a_addrs': forms.Textarea(attrs={
                'class': 'form-control', 'rows': 2, 'minlength': 5, 'maxlength': 100, 'required': True,
            }),
        }

    def clean_a_name(self):
        return self._clean_prefixed_name('a_name', 'Admin name')

    def clean_a_login_id(self):
        return self._clean_prefixed_login_id('a_login_id')

    def clean_a_email(self):
        return self._clean_prefixed_email('a_email')

    def clean_a_phone(self):
        return self._clean_prefixed_phone('a_phone')

    def clean_a_addrs(self):
        return self._clean_prefixed_addrs('a_addrs', 'Address')


class AdminRegistrationForm(AdminProfileForm):
    password, confirm_password = _strict_password_widgets()

    class Meta(AdminProfileForm.Meta):
        fields = AdminProfileForm.Meta.fields

    def clean_password(self):
        return validate_password_strength(self.cleaned_data.get('password', ''))

    def clean(self):
        cleaned = super().clean()
        if cleaned.get('password') and cleaned.get('password') != cleaned.get('confirm_password'):
            self.add_error('confirm_password', 'Passwords do not match.')
        return cleaned
