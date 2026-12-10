from django import forms
from django.contrib.auth import get_user_model
from .models import Complaint, ContactMessage, PoliceStation, StaffProfile
import re


class ComplaintForm(forms.ModelForm):

    class Meta:
        model = Complaint
        fields = [
            'full_name',
            'email',
            'phone',
            'locality',
            'police_station',
            'complaint_type',
            'incident_date',
            'subject',
            'description',
        ]

        widgets = {
            'description': forms.Textarea(attrs={
                'rows': 5,
                'placeholder': 'Describe your complaint in detail'})
            ,
            'incident_date':forms.DateInput(attrs={'type':'date'})
        }

    def clean_full_name(self):
        name = self.cleaned_data.get('full_name')

        if not re.fullmatch(r'[A-Za-z ]+', name):
            raise forms.ValidationError(
                "Name should contain only letters and spaces."
            )

        return name

    def clean_phone(self):
        phone = self.cleaned_data.get('phone')

        if not re.fullmatch(r'[6-9]\d{9}', phone):
            raise forms.ValidationError(
                "Enter a valid 10-digit Indian mobile number."
            )

        return phone

    def clean_subject(self):
        subject = self.cleaned_data.get('subject')

        if len(subject.strip()) < 5:
            raise forms.ValidationError(
                "Subject must contain at least 5 characters."
            )

        return subject

    def clean_description(self):
        description = self.cleaned_data.get('description')

        if len(description.strip()) < 20:
            raise forms.ValidationError(
                "Description must contain at least 20 characters."
            )

        return description



class ComplaintOTPForm(forms.Form):

    email = forms.EmailField(
        label="Email Address",
        widget=forms.EmailInput(attrs={
            'placeholder': 'Enter your email address'
        })
    )

    otp = forms.CharField(
        label="Enter OTP",
        max_length=6,
        min_length=6,
        widget=forms.TextInput(attrs={
            'placeholder': 'Enter 6-digit OTP',
            'maxlength': '6'
        })
    )

    def clean_otp(self):
        otp = self.cleaned_data.get('otp')

        if not otp.isdigit():
            raise forms.ValidationError(
                "OTP must contain only 6 digits."
            )

        return otp



class ComplaintStatusForm(forms.Form):
    reference = forms.CharField(
        label="Complaint Reference Number",
        max_length=20,
        widget=forms.TextInput(attrs={
            'placeholder': 'Enter your Complaint ID'
        })
    )

    def clean_reference(self):
        reference = self.cleaned_data.get('reference').strip().upper()

        if not reference.startswith('PC-'):
            raise forms.ValidationError(
                "Please enter a valid Complaint ID."
            )

        return reference



class ContactMessageForm(forms.ModelForm):

    class Meta:
        model = ContactMessage
        fields = ['name', 'email', 'subject', 'message']

        widgets = {
            'name': forms.TextInput(attrs={
                'placeholder': 'Enter your name'
            }),

            'email': forms.EmailInput(attrs={
                'placeholder': 'Enter your email address'
            }),

            'subject': forms.TextInput(attrs={
                'placeholder': 'Enter message subject'
            }),

            'message': forms.Textarea(attrs={
                'placeholder': 'Write your message here',
                'rows': 5
            }),
        }

    def clean_name(self):
        name = self.cleaned_data.get('name')

        if not name.replace(' ', '').isalpha():
            raise forms.ValidationError(
                "Name should contain only letters and spaces."
            )

        return name


class AdminLoginForm(forms.Form):
    username = forms.CharField(
        max_length=150,
        widget=forms.TextInput(attrs={
            'placeholder': 'Enter admin username'
        })
    )

    password = forms.CharField(
        widget=forms.PasswordInput(attrs={
            'placeholder': 'Enter admin password'
        })
    )


class StaffMFACodeForm(forms.Form):
    code = forms.CharField(
        label='Authenticator or recovery code',
        max_length=64,
        widget=forms.TextInput(attrs={
            'autocomplete': 'one-time-code',
            'inputmode': 'numeric',
            'placeholder': 'Enter your 6-digit code',
        }),
    )

    def clean_code(self):
        return self.cleaned_data['code'].strip().replace(' ', '').upper()


class StaffRoleForm(forms.Form):
    staff_user = forms.ModelChoiceField(
        label='Staff account',
        queryset=get_user_model().objects.none(),
    )
    role = forms.ChoiceField(choices=StaffProfile.ROLE_CHOICES)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['staff_user'].queryset = get_user_model().objects.filter(
            is_staff=True,
        ).order_by('username')


class StaffAccountForm(forms.Form):
    username = forms.CharField(max_length=150)
    email = forms.EmailField()
    role = forms.ChoiceField(choices=StaffProfile.ROLE_CHOICES)

    def clean_username(self):
        username = self.cleaned_data['username'].strip()
        if get_user_model().objects.filter(username__iexact=username).exists():
            raise forms.ValidationError('A staff account with this username already exists.')
        return username


class RetentionPolicyForm(forms.Form):
    complaint_retention_days = forms.IntegerField(
        label='Complaint retention period (days)',
        min_value=1,
        max_value=3650,
    )
    audit_retention_days = forms.IntegerField(
        label='Audit retention period (days)',
        min_value=1,
        max_value=3650,
    )
    approving_authority = forms.CharField(
        label='Approving authority',
        max_length=200,
        help_text='Name or reference for the authorized approving body.',
    )



class ComplaintStatusUpdateForm(forms.ModelForm):

    class Meta:
        model = Complaint
        fields = ['status']
        widgets = {
            'status': forms.Select()
        }


class ComplaintAdminUpdateForm(forms.ModelForm):
    assigned_officer = forms.ModelChoiceField(
        queryset=get_user_model().objects.none(),
        required=False,
        empty_label='Unassigned',
    )
    internal_note = forms.CharField(
        required=False,
        max_length=2000,
        widget=forms.Textarea(attrs={
            'rows': 4,
            'placeholder': 'Add a private note for authorized staff'
        })
    )

    class Meta:
        model = Complaint
        fields = ['status', 'assigned_station', 'assigned_officer']

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['assigned_station'].queryset = PoliceStation.objects.filter(
            is_active=True,
            is_verified=True
        )
        self.fields['assigned_officer'].queryset = get_user_model().objects.filter(
            is_staff=True,
            staff_profile__role=StaffProfile.CASE_OFFICER,
        ).order_by('username')


class PoliceStationForm(forms.ModelForm):
    class Meta:
        model = PoliceStation
        fields = [
            'name',
            'locality',
            'coverage_area',
            'address',
            'phone',
            'email',
            'is_active',
            'is_verified',
        ]
        widgets = {
            'coverage_area': forms.TextInput(attrs={
                'placeholder': 'Areas served by this station'
            }),
            'address': forms.Textarea(attrs={
                'rows': 3,
                'placeholder': 'Official station address'
            }),
            'phone': forms.TextInput(attrs={
                'placeholder': 'Verified contact number'
            }),
            'email': forms.EmailInput(attrs={
                'placeholder': 'Verified contact email (optional)'
            }),
        }