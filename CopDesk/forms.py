from django import forms
from .models import Complaint, ContactMessage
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



class ComplaintStatusUpdateForm(forms.ModelForm):

    class Meta:
        model = Complaint
        fields = ['status']
        widgets = {
            'status': forms.Select()
        }