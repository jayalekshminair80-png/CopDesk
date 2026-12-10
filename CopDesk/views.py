import base64
import io
import csv
import logging
import secrets
from datetime import timedelta, date
from smtplib import SMTPException
from functools import wraps

import pyotp
import qrcode
from cryptography.fernet import Fernet, InvalidToken
from qrcode.image.svg import SvgPathImage

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.forms import PasswordChangeForm
from django.contrib.auth import update_session_auth_hash
from django.utils import timezone
from django.core.mail import send_mail
from django.core.paginator import Paginator
from django.core.exceptions import ImproperlyConfigured
from django.contrib.auth.hashers import check_password, make_password
from django.contrib import messages
from django.contrib.auth import authenticate, login as auth_login, logout
from django.db.models import Count
from django.db.models.functions import TruncMonth
from django.http import HttpResponse
from django.shortcuts import render, redirect, get_object_or_404
from django.db import IntegrityError, models, transaction
from django.urls import reverse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST

from .models import (
    Complaint,
    ComplaintNote,
    ComplaintOTP,
    ComplaintStatusHistory,
    ContactMessage,
    PoliceStation,
    AuditEvent,
    RetentionPolicy,
    StaffNotification,
    StaffProfile,
)
from .forms import (
    AdminLoginForm,
    ComplaintAdminUpdateForm,
    ComplaintForm,
    ComplaintOTPForm,
    ComplaintStatusForm,
    ComplaintStatusUpdateForm,
    ContactMessageForm,
    PoliceStationForm,
    RetentionPolicyForm,
    StaffAccountForm,
    StaffMFACodeForm,
    StaffRoleForm,
)

from django.contrib.auth.decorators import login_required

logger = logging.getLogger(__name__)

def home(request):
    return render(request,"home.html")

def about(request):
    return render(request,"about.html")


def file_complaint(request):

    if request.method == 'POST':

        action = request.POST.get('action')

        if action == 'save_draft':
            form = ComplaintForm()
            draft = {
                field_name: request.POST.get(field_name, '')
                for field_name in form.fields
            }
            if not any(value.strip() for value in draft.values()):
                messages.info(request, 'Enter some complaint details before saving a draft.')
                return redirect('CopDesk:file_complaint')

            request.session['complaint_draft'] = draft
            messages.success(
                request,
                'Your draft is saved in this browser session. Return to File a complaint to continue.',
            )
            return redirect('CopDesk:home')

        if action == 'send_otp':

            form = ComplaintForm(request.POST)

            if form.is_valid():

                data = form.cleaned_data.copy()

               
                data['incident_date'] = data['incident_date'].isoformat()

                request.session['complaint_draft'] = data

                email = data['email']

                
                ComplaintOTP.objects.filter(email=email).delete()

                
                otp = str(secrets.randbelow(900000) + 100000)

                ComplaintOTP.objects.create(
                    email=email,
                    otp=otp
                )

                try:
                    send_mail(
                        'PoliceConnect - Email Verification',
                        f'Your OTP for complaint registration is {otp}. '
                        'It is valid for 5 minutes.',
                        None,
                        [email],
                        fail_silently=False,
                    )

                    messages.success(
                        request,
                        'OTP sent successfully to your email address.'
                    )

                    return render(
                        request,
                        'file_complaint.html',
                        {
                            'form': form,
                            'otp_form': ComplaintOTPForm(),
                            'otp_sent': True
                        }
                    )

                except (SMTPException, OSError, ValueError):
                    ComplaintOTP.objects.filter(email=email).delete()

                    messages.error(
                        request,
                        'Unable to send OTP. Please check your email configuration.'
                    )

            return render(
                request,
                'file_complaint.html',
                {'form': form}
            )

        
        elif action == 'resend_otp':

            data = request.session.get('complaint_draft')

            if not data:
                messages.error(request, 'Please fill the complaint form again.')
                return redirect('CopDesk:file_complaint')

            email = data['email']

            ComplaintOTP.objects.filter(email=email).delete()

            otp = str(secrets.randbelow(900000) + 100000)

            ComplaintOTP.objects.create(
                email=email,
                otp=otp
            )

            try:
                send_mail(
                    'PoliceConnect - New OTP',
                    f'Your new OTP is {otp}. It is valid for 5 minutes.',
                    None,
                    [email],
                    fail_silently=False,
                )

                messages.success(request, 'A new OTP has been sent.')

            except (SMTPException, OSError, ValueError):
                ComplaintOTP.objects.filter(email=email).delete()
                messages.error(request, 'Unable to resend OTP.')

            return render(
                request,
                'file_complaint.html',
                {
                    'form': ComplaintForm(initial=data),
                    'otp_form': ComplaintOTPForm(),
                    'otp_sent': True
                }
            )

        
        elif action == 'verify_otp':

            otp_form = ComplaintOTPForm(request.POST)

            data = request.session.get('complaint_draft')

            if not data:
                messages.error(request, 'Please submit your complaint details again.')
                return redirect('CopDesk:file_complaint')

            if otp_form.is_valid():

                email = otp_form.cleaned_data['email']
                entered_otp = otp_form.cleaned_data['otp']

                if email != data['email']:

                    messages.error(
                        request,
                        'Please enter the same email used in your complaint.'
                    )

                else:

                    otp_record = ComplaintOTP.objects.filter(
                        email=email
                    ).first()

                    if not otp_record:

                        messages.error(
                            request,
                            'OTP not found. Please request a new OTP.'
                        )

                    elif timezone.now() - otp_record.created_at > timedelta(minutes=5):

                        otp_record.delete()

                        messages.error(
                            request,
                            'OTP expired. Please request a new OTP.'
                        )

                    elif otp_record.attempts >= 3:

                        otp_record.delete()

                        messages.error(
                            request,
                            'Maximum attempts reached. Request a new OTP.'
                        )

                    elif otp_record.otp != entered_otp:

                        otp_record.attempts += 1
                        otp_record.save()

                        messages.error(
                            request,
                            'Incorrect OTP. Please try again.'
                        )

                    else:

                       
                        otp_record.is_verified = True
                        otp_record.save()

                        data['incident_date'] = date.fromisoformat(
                            data['incident_date']
                        )

                       
                        complaint = Complaint.objects.create(**data)
                        ComplaintStatusHistory.objects.create(
                            complaint=complaint,
                            status=complaint.status,
                        )

                        otp_record.delete()

                        
                        del request.session['complaint_draft']

                        
                        try:
                            send_mail(
                                'Complaint Successfully Registered - PoliceConnect',

                                f"""
                                                Dear {complaint.full_name},

                                                Your complaint has been successfully registered.

                                                Complaint ID: {complaint.complaint_id}

                                                Complaint Type: {complaint.complaint_type}

                                                Police Station: {complaint.police_station}

                                                Current Status: {complaint.status}

                                                Thank you,
                                                PoliceConnect Team
                                                """,
                                None,
                                [complaint.email],
                                fail_silently=False,
                            )

                            messages.success(
                                request,
                                f'Complaint registered successfully! '
                                f'Your Complaint ID is {complaint.complaint_id}. '
                                'Confirmation email sent.'
                            )

                        except (SMTPException, OSError, ValueError):

                            messages.warning(
                                request,
                                f'Complaint registered successfully! '
                                f'Your Complaint ID is {complaint.complaint_id}. '
                                'Confirmation email could not be sent.'
                            )

                        request.session['complaint_receipt_id'] = complaint.complaint_id
                        return redirect('CopDesk:complaint_receipt')

            return render(
                request,
                'file_complaint.html',
                {
                    'form': ComplaintForm(initial=data),
                    'otp_form': otp_form,
                    'otp_sent': True
                }
            )

    form = ComplaintForm(initial=request.session.get('complaint_draft') or None)

    return render(
        request,
        'file_complaint.html',
        {'form': form}
    )


def complaint_status(request):
    form = ComplaintStatusForm(request.GET or None)
    result = None
    searched = False

    if request.GET:
        searched = True

        if form.is_valid():
            reference = form.cleaned_data['reference']

            result = Complaint.objects.filter(
                complaint_id=reference
            ).values(
                'complaint_id',
                'status',
                'created_at',
                'updated_at',
                'assigned_station__name',
            ).first()
            if result:
                result['status_history'] = list(
                    ComplaintStatusHistory.objects.filter(
                        complaint__complaint_id=reference
                    ).values('status', 'created_at')
                )

    return render(request, 'complaint_status.html', {
        'form': form,
        'complaint': result if request.GET and form.is_valid() else None,
        'searched': searched
    })


@never_cache
def complaint_receipt(request):
    complaint_id = request.session.get('complaint_receipt_id')
    if not complaint_id:
        messages.info(request, 'No recent complaint receipt is available in this browser session.')
        return redirect('CopDesk:file_complaint')

    receipt = Complaint.objects.filter(complaint_id=complaint_id).values(
        'complaint_id', 'created_at'
    ).first()
    if not receipt:
        request.session.pop('complaint_receipt_id', None)
        messages.error(request, 'The complaint receipt could not be found. Please contact support.')
        return redirect('CopDesk:file_complaint')

    return render(request, 'complaint_receipt.html', {'receipt': receipt})


def station_directory(request):
    query = request.GET.get('q', '').strip()
    stations = PoliceStation.objects.filter(is_active=True, is_verified=True)
    if query:
        stations = stations.filter(
            models.Q(name__icontains=query)
            | models.Q(locality__icontains=query)
            | models.Q(coverage_area__icontains=query)
        )
    return render(request, 'station_directory.html', {
        'stations': stations,
        'search_query': query,
    })


def help_page(request):
    return render(request, 'help.html')


def privacy_page(request):
    return render(request, 'privacy.html')


def _send_status_update_email(request, complaint):
    tracking_url = request.build_absolute_uri(reverse('CopDesk:complaint_status'))
    try:
        send_mail(
            'PoliceConnect complaint status updated',
            (
                f'The status for complaint {complaint.complaint_id} has changed to '
                f'{complaint.status}.\n\n'
                f'You can check the latest status at: {tracking_url}\n\n'
                'Please use your complaint reference number to view the update.'
            ),
            None,
            [complaint.email],
            fail_silently=False,
        )
    except (SMTPException, OSError, ValueError):
        logger.exception(
            'Could not send status update email for complaint %s',
            complaint.complaint_id,
        )
        messages.warning(
            request,
            'The complaint update was saved, but its email notification could not be sent.',
        )
        return False
    return True

def contact(request):
    if request.method == 'POST':
        form = ContactMessageForm(request.POST)

        if form.is_valid():
            form.save()
            messages.success(
                request,
                "Your message has been sent successfully!"
            )
            return redirect('CopDesk:contact')

    else:
        form = ContactMessageForm()

    return render(request, "contact.html", {
        'form': form
    })



def _staff_profile(user):
    profile, _ = StaffProfile.objects.get_or_create(
        user=user,
        defaults={
            'role': (
                StaffProfile.ADMINISTRATOR if user.is_superuser
                else StaffProfile.CASE_OFFICER
            )
        },
    )
    return profile


def _audit(actor, action, target_type='', target_id='', metadata=None):
    AuditEvent.objects.create(
        actor=actor,
        action=action,
        target_type=target_type,
        target_id=str(target_id) if target_id else '',
        metadata=metadata or {},
    )


def _fernet():
    try:
        return Fernet(settings.MFA_ENCRYPTION_KEY.encode('ascii'))
    except (AttributeError, UnicodeEncodeError, ValueError) as error:
        raise ImproperlyConfigured(
            'MFA_ENCRYPTION_KEY must be a valid Fernet key.'
        ) from error


def _encrypt_totp_secret(secret):
    return _fernet().encrypt(secret.encode('ascii')).decode('ascii')


def _decrypt_totp_secret(profile):
    try:
        return _fernet().decrypt(
            profile.encrypted_totp_secret.encode('ascii')
        ).decode('ascii')
    except (InvalidToken, UnicodeEncodeError, ValueError) as error:
        raise ImproperlyConfigured(
            'The configured MFA key cannot decrypt a staff authenticator secret.'
        ) from error


def _pending_staff_user(request):
    user_id = request.session.get('pending_staff_user_id')
    started_at = request.session.get('pending_staff_started')
    if not user_id or not started_at:
        return None
    if timezone.now().timestamp() - started_at > 300:
        _clear_pending_staff(request)
        return None
    user = get_user_model().objects.filter(pk=user_id, is_staff=True).first()
    if user is None:
        _clear_pending_staff(request)
    return user


def _clear_pending_staff(request):
    for key in (
        'pending_staff_user_id',
        'pending_staff_started',
        'pending_staff_attempts',
        'pending_totp_secret',
    ):
        request.session.pop(key, None)


def _start_staff_mfa(request, user):
    profile = _staff_profile(user)
    request.session['pending_staff_user_id'] = user.pk
    request.session['pending_staff_started'] = timezone.now().timestamp()
    request.session['pending_staff_attempts'] = 0
    request.session.set_expiry(300)
    if profile.totp_enabled:
        return redirect('CopDesk:admin_mfa_challenge')

    secret = pyotp.random_base32()
    profile.encrypted_totp_secret = _encrypt_totp_secret(secret)
    profile.save(update_fields=['encrypted_totp_secret'])
    request.session['pending_totp_secret'] = secret
    return redirect('CopDesk:admin_mfa_setup')


def _complete_staff_login(request, user):
    auth_login(request, user)
    request.session['staff_mfa_verified'] = True
    request.session.pop('staff_password_change_required', None)
    request.session.set_expiry(None)
    _clear_pending_staff(request)
    _audit(user, 'staff.login', 'staff', user.pk)


def _staff_role(user):
    return _staff_profile(user).role


def _staff_cases(user):
    complaints = Complaint.objects.all()
    if _staff_role(user) == StaffProfile.CASE_OFFICER:
        complaints = complaints.filter(assigned_officer=user)
    return complaints


def _consume_totp_counter(profile, counter):
    return StaffProfile.objects.filter(pk=profile.pk).filter(
        models.Q(last_totp_counter__lt=counter)
        | models.Q(last_totp_counter__isnull=True)
    ).update(last_totp_counter=counter) == 1


def staff_roles_required(*allowed_roles):
    def decorator(view_func):
        @login_required(login_url='CopDesk:admin_login')
        @wraps(view_func)
        def wrapped(request, *args, **kwargs):
            if not request.user.is_staff:
                messages.error(request, "You don't have staff access.")
                return redirect('CopDesk:admin_login')
            if not request.session.get('staff_mfa_verified'):
                return redirect('CopDesk:admin_login')
            profile = _staff_profile(request.user)
            if (
                profile.role not in allowed_roles
                and not request.user.is_superuser
            ):
                messages.error(request, 'Your staff role does not allow that action.')
                return redirect('CopDesk:admin_dashboard')
            request.staff_profile = profile
            return view_func(request, *args, **kwargs)
        return wrapped
    return decorator


def _notify_staff(complaint, actor):
    recipient_ids = set(
        StaffProfile.objects.filter(
            role__in=(StaffProfile.ADMINISTRATOR, StaffProfile.SUPERVISOR),
            user__is_staff=True,
        ).values_list('user_id', flat=True)
    )
    if complaint.assigned_officer_id:
        recipient_ids.add(complaint.assigned_officer_id)
    recipient_ids.discard(actor.pk)
    recipients = get_user_model().objects.filter(
        pk__in=recipient_ids,
        is_staff=True,
    )
    notification_text = (
        f'Complaint {complaint.complaint_id} has been updated. '
        'Sign in to review the case.'
    )
    for recipient in recipients:
        StaffNotification.objects.create(
            recipient=recipient,
            complaint=complaint,
            message=notification_text,
        )
        if recipient.email:
            try:
                send_mail(
                    'PoliceConnect staff notification',
                    'A complaint record was updated in the staff portal. '
                    'Sign in to review your assigned case.',
                    None,
                    [recipient.email],
                    fail_silently=False,
                )
            except (SMTPException, OSError, ValueError):
                logger.exception(
                    'Could not send staff notification email to user %s',
                    recipient.pk,
                )


@never_cache
def admin_login(request):
    if (
        request.user.is_authenticated
        and request.user.is_staff
        and request.session.get('staff_password_change_required')
    ):
        return redirect('CopDesk:admin_password_change')
    if (
        request.user.is_authenticated
        and request.user.is_staff
        and request.session.get('staff_mfa_verified')
    ):
        return redirect('CopDesk:admin_dashboard')
    if request.user.is_authenticated and request.user.is_staff:
        return _start_staff_mfa(request, request.user)

    if request.method == 'POST':
        form = AdminLoginForm(request.POST)
        if form.is_valid():
            user = authenticate(
                request,
                username=form.cleaned_data['username'],
                password=form.cleaned_data['password'],
            )
            if user is not None and user.is_staff:
                profile = _staff_profile(user)
                if profile.must_change_password:
                    auth_login(request, user)
                    request.session['staff_password_change_required'] = True
                    request.session.set_expiry(900)
                    return redirect('CopDesk:admin_password_change')
                return _start_staff_mfa(request, user)
            messages.error(
                request,
                "Invalid credentials or you don't have staff access.",
            )
    else:
        form = AdminLoginForm()
    return render(request, 'admin_login.html', {'form': form})


@never_cache
@login_required(login_url='CopDesk:admin_login')
def admin_password_change(request):
    if (
        not request.user.is_staff
        or not request.session.get('staff_password_change_required')
    ):
        return redirect('CopDesk:admin_login')

    profile = _staff_profile(request.user)
    if not profile.must_change_password:
        request.session.pop('staff_password_change_required', None)
        return _start_staff_mfa(request, request.user)

    form = PasswordChangeForm(request.user, request.POST or None)
    if request.method == 'POST' and form.is_valid():
        user = form.save()
        profile.must_change_password = False
        profile.save(update_fields=['must_change_password'])
        update_session_auth_hash(request, user)
        request.session.pop('staff_password_change_required', None)
        messages.success(
            request,
            'Password updated. Now set up your authenticator to finish signing in.',
        )
        return _start_staff_mfa(request, user)

    return render(request, 'admin_password_change.html', {'form': form})


@never_cache
def admin_mfa_setup(request):
    user = _pending_staff_user(request)
    secret = request.session.get('pending_totp_secret')
    if user is None or not secret:
        messages.error(request, 'Your sign-in attempt expired. Please sign in again.')
        return redirect('CopDesk:admin_login')

    form = StaffMFACodeForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        totp = pyotp.TOTP(secret)
        code = form.cleaned_data['code']
        now = timezone.now()
        matched_counter = next(
            (
                counter
                for counter in range(
                    max(0, int(now.timestamp() // totp.interval) - 1),
                    int(now.timestamp() // totp.interval) + 2,
                )
                if totp.at(counter * totp.interval) == code
            ),
            None,
        )
        if matched_counter is None:
            attempts = request.session.get('pending_staff_attempts', 0) + 1
            request.session['pending_staff_attempts'] = attempts
            if attempts >= 5:
                _clear_pending_staff(request)
                messages.error(
                    request,
                    'Too many verification attempts. Sign in again.',
                )
                return redirect('CopDesk:admin_login')
            form.add_error('code', 'Enter the current code from your authenticator app.')
        else:
            profile = _staff_profile(user)
            recovery_codes = [
                secrets.token_hex(6).upper()
                for _ in range(10)
            ]
            profile.encrypted_totp_secret = _encrypt_totp_secret(secret)
            profile.totp_enabled = True
            profile.recovery_code_hashes = [
                make_password(code) for code in recovery_codes
            ]
            profile.last_totp_counter = matched_counter
            profile.save(update_fields=[
                'encrypted_totp_secret',
                'totp_enabled',
                'recovery_code_hashes',
                'last_totp_counter',
            ])
            _complete_staff_login(request, user)
            return render(request, 'admin_mfa_recovery_codes.html', {
                'recovery_codes': recovery_codes,
            })

    provisioning_uri = pyotp.TOTP(secret).provisioning_uri(
        name=user.email or user.get_username(),
        issuer_name='PoliceConnect staff',
    )
    qr_image = qrcode.make(
        provisioning_uri,
        image_factory=SvgPathImage,
    )
    qr_buffer = io.BytesIO()
    qr_image.save(qr_buffer)
    qr_code_data = base64.b64encode(qr_buffer.getvalue()).decode('ascii')

    return render(request, 'admin_mfa_setup.html', {
        'form': form,
        'qr_code_data': qr_code_data,
    })


@never_cache
def admin_mfa_challenge(request):
    user = _pending_staff_user(request)
    if user is None:
        messages.error(request, 'Your sign-in attempt expired. Please sign in again.')
        return redirect('CopDesk:admin_login')
    profile = _staff_profile(user)
    if not profile.totp_enabled or not profile.encrypted_totp_secret:
        return _start_staff_mfa(request, user)

    form = StaffMFACodeForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        code = form.cleaned_data['code']
        secret = _decrypt_totp_secret(profile)
        totp = pyotp.TOTP(secret)
        now = timezone.now()
        current_counter = int(now.timestamp() // totp.interval)
        matched_counter = next(
            (
                counter
                for counter in range(
                    max(0, current_counter - 1),
                    current_counter + 2,
                )
                if counter > (profile.last_totp_counter or -1)
                and totp.at(counter * totp.interval) == code
            ),
            None,
        )
        if matched_counter is not None and _consume_totp_counter(profile, matched_counter):
            _complete_staff_login(request, user)
            return redirect('CopDesk:admin_dashboard')

        used_hash = next(
            (
                hashed_code
                for hashed_code in profile.recovery_code_hashes
                if check_password(code, hashed_code)
            ),
            None,
        )
        if used_hash:
            profile.recovery_code_hashes.remove(used_hash)
            profile.save(update_fields=['recovery_code_hashes'])
            _complete_staff_login(request, user)
            messages.warning(
                request,
                'A recovery code was used. Keep your remaining codes secure.',
            )
            return redirect('CopDesk:admin_dashboard')

        attempts = request.session.get('pending_staff_attempts', 0) + 1
        request.session['pending_staff_attempts'] = attempts
        if attempts >= 5:
            _clear_pending_staff(request)
            messages.error(request, 'Too many verification attempts. Sign in again.')
            return redirect('CopDesk:admin_login')
        form.add_error('code', 'That code is not valid. Try again.')

    return render(request, 'admin_mfa_challenge.html', {'form': form})


@staff_roles_required(
    StaffProfile.ADMINISTRATOR,
    StaffProfile.SUPERVISOR,
    StaffProfile.CASE_OFFICER,
)
def admin_dashboard(request):
    _audit(request.user, 'staff.dashboard_viewed', 'staff', request.user.pk)
    complaints = _staff_cases(request.user)
    context = {
        'total_complaints': complaints.count(),
        'pending_complaints': complaints.filter(status='Pending').count(),
        'in_progress_complaints': complaints.filter(status='In Progress').count(),
        'resolved_complaints': complaints.filter(status='Resolved').count(),
        'recent_notifications': StaffNotification.objects.filter(
            recipient=request.user,
            read_at__isnull=True,
        )[:5],
        'staff_role': request.staff_profile.role,
    }
    if request.staff_profile.role in (
        StaffProfile.ADMINISTRATOR,
        StaffProfile.SUPERVISOR,
    ):
        context.update({
            'total_messages': ContactMessage.objects.count(),
            'unread_messages': ContactMessage.objects.filter(is_read=False).count(),
        })
    if request.staff_profile.role == StaffProfile.ADMINISTRATOR:
        context['total_stations'] = PoliceStation.objects.count()
    return render(request, 'admin_dashboard.html', context)


@login_required(login_url='CopDesk:admin_login')
@require_POST
def admin_logout(request):
    if request.user.is_staff and request.session.get('staff_mfa_verified'):
        _audit(request.user, 'staff.logout', 'staff', request.user.pk)
    logout(request)
    messages.success(request, "You have logged out successfully.")
    return redirect('CopDesk:admin_login')


@staff_roles_required(
    StaffProfile.ADMINISTRATOR,
    StaffProfile.SUPERVISOR,
    StaffProfile.CASE_OFFICER,
)
def admin_complaints(request):
    _audit(request.user, 'complaints.queue_viewed', 'complaints')
    query = request.GET.get('search', '').strip()
    complaints = _staff_cases(request.user).select_related(
        'assigned_station',
        'assigned_officer',
    ).order_by('-created_at')

    if query:
        complaints = complaints.filter(
            models.Q(complaint_id__icontains=query)
            | models.Q(full_name__icontains=query)
            | models.Q(email__icontains=query)
            | models.Q(police_station__icontains=query)
        )

    status_filter = request.GET.get('status', '').strip()
    valid_statuses = {value for value, _ in Complaint.STATUS_CHOICES}
    if status_filter in valid_statuses:
        complaints = complaints.filter(status=status_filter)
    elif status_filter:
        messages.error(request, 'Choose a valid complaint status filter.')

    station_filter = request.GET.get('station', '').strip()
    if station_filter:
        if station_filter.isdigit():
            complaints = complaints.filter(assigned_station_id=int(station_filter))
        else:
            messages.error(request, 'Choose a valid station filter.')

    date_from = request.GET.get('date_from', '').strip()
    date_to = request.GET.get('date_to', '').strip()
    for param, lookup in (
        (date_from, 'created_at__date__gte'),
        (date_to, 'created_at__date__lte'),
    ):
        if param:
            try:
                complaints = complaints.filter(**{lookup: date.fromisoformat(param)})
            except ValueError:
                messages.error(request, 'Enter dates using YYYY-MM-DD.')

    age_days = request.GET.get('age_days', '').strip()
    if age_days:
        try:
            age_limit = int(age_days)
            if not 1 <= age_limit <= 3650:
                raise ValueError
            complaints = complaints.filter(
                created_at__date__lte=timezone.localdate() - timedelta(days=age_limit),
            ).exclude(status='Resolved')
        except ValueError:
            messages.error(request, 'Age must be a whole number between 1 and 3650.')
            age_days = ''

    if request.GET.get('follow_up') == 'yes':
        complaints = complaints.filter(
            created_at__date__lte=timezone.localdate() - timedelta(days=14),
        ).exclude(status='Resolved')

    query_params = request.GET.copy()
    query_params.pop('page', None)
    query_string = query_params.urlencode()
    page_obj = Paginator(complaints, 20).get_page(request.GET.get('page'))
    follow_up_cutoff = timezone.localdate() - timedelta(days=14)
    for complaint in page_obj.object_list:
        complaint.needs_follow_up = (
            complaint.status != 'Resolved'
            and complaint.created_at.date() <= follow_up_cutoff
        )

    return render(request, 'admin_complaints.html', {
        'complaints': page_obj.object_list,
        'page_obj': page_obj,
        'search_query': query,
        'status_choices': Complaint.STATUS_CHOICES,
        'status_filter': status_filter,
        'station_filter': station_filter,
        'date_from': date_from,
        'date_to': date_to,
        'age_days': age_days,
        'stations': PoliceStation.objects.filter(
            is_active=True,
            is_verified=True,
        ),
        'query_string': query_string,
    })


@staff_roles_required(
    StaffProfile.ADMINISTRATOR,
    StaffProfile.SUPERVISOR,
    StaffProfile.CASE_OFFICER,
)
@require_POST
def admin_update_complaint_status(request, complaint_id):
    complaint = get_object_or_404(
        _staff_cases(request.user),
        complaint_id=complaint_id,
    )
    previous_status = complaint.status
    form = ComplaintStatusUpdateForm(request.POST, instance=complaint)
    if form.is_valid():
        with transaction.atomic():
            complaint = form.save()
            if complaint.status != previous_status:
                ComplaintStatusHistory.objects.create(
                    complaint=complaint,
                    previous_status=previous_status,
                    status=complaint.status,
                    changed_by=request.user,
                )
                _audit(
                    request.user,
                    'complaint.status_changed',
                    'complaint',
                    complaint.complaint_id,
                    {'from': previous_status, 'to': complaint.status},
                )
                _notify_staff(complaint, request.user)
        if complaint.status != previous_status:
            _send_status_update_email(request, complaint)
        messages.success(request, "Complaint status updated successfully!")
    else:
        messages.error(request, "Unable to update complaint status.")
    return redirect('CopDesk:admin_complaints')


@staff_roles_required(
    StaffProfile.ADMINISTRATOR,
    StaffProfile.SUPERVISOR,
    StaffProfile.CASE_OFFICER,
)
def admin_complaint_detail(request, complaint_id):
    complaint = get_object_or_404(
        _staff_cases(request.user).select_related('assigned_station', 'assigned_officer'),
        complaint_id=complaint_id,
    )
    _audit(request.user, 'complaint.viewed', 'complaint', complaint.complaint_id)
    if request.method == 'POST':
        previous_status = complaint.status
        previous_station_id = complaint.assigned_station_id
        previous_officer_id = complaint.assigned_officer_id
        form = ComplaintAdminUpdateForm(request.POST, instance=complaint)
        if request.staff_profile.role == StaffProfile.CASE_OFFICER:
            form.fields.pop('assigned_station')
            form.fields.pop('assigned_officer')
        if form.is_valid():
            internal_note = form.cleaned_data['internal_note'].strip()
            with transaction.atomic():
                complaint = form.save()
                if complaint.status != previous_status:
                    ComplaintStatusHistory.objects.create(
                        complaint=complaint,
                        previous_status=previous_status,
                        status=complaint.status,
                        changed_by=request.user,
                    )
                    _audit(
                        request.user,
                        'complaint.status_changed',
                        'complaint',
                        complaint.complaint_id,
                        {'from': previous_status, 'to': complaint.status},
                    )
                if (
                    complaint.assigned_station_id != previous_station_id
                    or complaint.assigned_officer_id != previous_officer_id
                ):
                    _audit(
                        request.user,
                        'complaint.assignment_changed',
                        'complaint',
                        complaint.complaint_id,
                        {
                            'station_id': complaint.assigned_station_id,
                            'officer_id': complaint.assigned_officer_id,
                        },
                    )
                if internal_note:
                    ComplaintNote.objects.create(
                        complaint=complaint,
                        author=request.user,
                        note=internal_note,
                    )
                    _audit(
                        request.user,
                        'complaint.note_added',
                        'complaint',
                        complaint.complaint_id,
                    )
            if (
                complaint.status != previous_status
                or complaint.assigned_station_id != previous_station_id
                or complaint.assigned_officer_id != previous_officer_id
            ):
                _notify_staff(complaint, request.user)
            if complaint.status != previous_status:
                _send_status_update_email(request, complaint)
            messages.success(request, 'Complaint updates saved.')
            return redirect('CopDesk:admin_complaint_detail', complaint_id=complaint_id)
    else:
        form = ComplaintAdminUpdateForm(instance=complaint)
        if request.staff_profile.role == StaffProfile.CASE_OFFICER:
            form.fields.pop('assigned_station')
            form.fields.pop('assigned_officer')

    return render(request, 'admin_complaint_detail.html', {
        'complaint': complaint,
        'form': form,
        'status_history': complaint.status_history.select_related('changed_by'),
        'internal_notes': complaint.internal_notes.select_related('author'),
    })


@staff_roles_required(StaffProfile.ADMINISTRATOR)
def admin_stations(request, station_id=None):
    _audit(
        request.user,
        'station.viewed' if station_id else 'stations.listed',
        'station',
        station_id or '',
    )
    station = get_object_or_404(PoliceStation, pk=station_id) if station_id else None
    if request.method == 'POST':
        form = PoliceStationForm(request.POST, instance=station)
        if form.is_valid():
            station = form.save()
            _audit(request.user, 'station.saved', 'station', station.pk)
            messages.success(request, 'Station directory entry saved.')
            return redirect('CopDesk:admin_station_edit', station_id=station.pk)
    else:
        form = PoliceStationForm(instance=station)

    return render(request, 'admin_stations.html', {
        'form': form,
        'station': station,
        'stations': PoliceStation.objects.all(),
    })


@staff_roles_required(StaffProfile.ADMINISTRATOR, StaffProfile.SUPERVISOR)
def admin_contact_messages(request):
    query = request.GET.get('search', '').strip()
    contact_messages = ContactMessage.objects.all().order_by('-created_at')
    if query:
        contact_messages = contact_messages.filter(
            models.Q(name__icontains=query)
            | models.Q(email__icontains=query)
            | models.Q(subject__icontains=query)
        )
    page_obj = Paginator(contact_messages, 20).get_page(request.GET.get('page'))
    _audit(request.user, 'contact_messages.listed', 'contact_messages')
    return render(request, 'admin_contact_messages.html', {
        'contact_messages': page_obj.object_list,
        'page_obj': page_obj,
        'search_query': query,
    })


@staff_roles_required(StaffProfile.ADMINISTRATOR, StaffProfile.SUPERVISOR)
def admin_view_message(request, message_id):
    contact_message = get_object_or_404(ContactMessage, pk=message_id)
    _audit(request.user, 'contact_message.viewed', 'contact_message', message_id)
    if not contact_message.is_read:
        contact_message.is_read = True
        contact_message.save(update_fields=['is_read'])
    return render(request, 'admin_view_message.html', {
        'contact_message': contact_message,
    })


@staff_roles_required(StaffProfile.ADMINISTRATOR)
@never_cache
def admin_add_staff(request):
    form = StaffAccountForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        password_characters = 'ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz23456789'
        temporary_password = ''.join(
            secrets.choice(password_characters)
            for _ in range(8)
        )
        try:
            with transaction.atomic():
                user = get_user_model().objects.create_user(
                    username=form.cleaned_data['username'],
                    email=form.cleaned_data['email'],
                    password=temporary_password,
                    is_staff=True,
                )
                profile = StaffProfile.objects.create(
                    user=user,
                    role=form.cleaned_data['role'],
                    must_change_password=True,
                )
                _audit(
                    request.user,
                    'staff.account_created',
                    'staff',
                    user.pk,
                    {'role': profile.role},
                )
        except IntegrityError:
            form.add_error(
                'username',
                'That username is already in use. Choose another.',
            )
        else:
            return render(request, 'admin_add_staff.html', {
                'form': StaffAccountForm(),
                'created_user': user,
                'temporary_password': temporary_password,
                'created_role': profile.get_role_display(),
            })

    return render(request, 'admin_add_staff.html', {'form': form})


@staff_roles_required(StaffProfile.ADMINISTRATOR)
def admin_staff_roles(request):
    _audit(request.user, 'staff.roles_viewed', 'staff')
    form = StaffRoleForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        user = form.cleaned_data['staff_user']
        role = form.cleaned_data['role']
        profile = _staff_profile(user)
        old_role = profile.role
        administrators = StaffProfile.objects.filter(
            role=StaffProfile.ADMINISTRATOR,
            user__is_staff=True,
        ).count()
        if (
            profile.role == StaffProfile.ADMINISTRATOR
            and role != StaffProfile.ADMINISTRATOR
            and administrators <= 1
        ):
            form.add_error('role', 'At least one administrator account must remain.')
        elif user == request.user and role != StaffProfile.ADMINISTRATOR:
            form.add_error('role', 'You cannot remove your own administrator access.')
        else:
            profile.role = role
            profile.save(update_fields=['role'])
            _audit(
                request.user,
                'staff.role_changed',
                'staff',
                user.pk,
                {'from': old_role, 'to': role},
            )
            messages.success(request, 'Staff role updated.')
            return redirect('CopDesk:admin_staff_roles')

    return render(request, 'admin_staff_roles.html', {
        'form': form,
        'staff_profiles': StaffProfile.objects.filter(
            user__is_staff=True,
        ).select_related('user').order_by('user__username'),
    })


@staff_roles_required(StaffProfile.ADMINISTRATOR)
def admin_audit_log(request):
    _audit(request.user, 'audit_log.viewed', 'audit_log')
    events = AuditEvent.objects.select_related('actor')[:200]
    return render(request, 'admin_audit_log.html', {'events': events})


@staff_roles_required(StaffProfile.ADMINISTRATOR)
def admin_retention_status(request):
    _audit(request.user, 'retention_policy.viewed', 'retention_policy')
    policy = RetentionPolicy.objects.first()
    initial = None
    if policy:
        initial = {
            'complaint_retention_days': policy.complaint_retention_days,
            'audit_retention_days': policy.audit_retention_days,
            'approving_authority': policy.approving_authority,
        }
    form = RetentionPolicyForm(request.POST or None, initial=initial)
    if request.method == 'POST' and form.is_valid():
        if policy is None:
            policy = RetentionPolicy()
        policy.complaint_retention_days = form.cleaned_data['complaint_retention_days']
        policy.audit_retention_days = form.cleaned_data['audit_retention_days']
        policy.approving_authority = form.cleaned_data['approving_authority'].strip()
        policy.approved_by = request.user
        policy.approved_at = timezone.now()
        policy.save()
        _audit(
            request.user,
            'retention_policy.approved',
            'retention_policy',
            str(policy.pk),
            {
                'complaint_retention_days': policy.complaint_retention_days,
                'audit_retention_days': policy.audit_retention_days,
                'approving_authority': policy.approving_authority,
            },
        )
        messages.success(
            request,
            'Retention policy approved and recorded. Automatic deletion remains disabled.',
        )
        return redirect('CopDesk:admin_retention_status')
    return render(request, 'admin_retention_status.html', {
        'form': form,
        'policy': policy,
    })


@staff_roles_required(StaffProfile.ADMINISTRATOR, StaffProfile.SUPERVISOR)
def admin_aggregate_report(request):
    _audit(request.user, 'report.viewed', 'aggregate_report')
    monthly = (
        Complaint.objects
        .annotate(month=TruncMonth('created_at'))
        .values('month')
        .annotate(total=Count('pk'))
        .order_by('-month')[:12]
    )
    statuses = Complaint.objects.values('status').annotate(
        total=Count('pk'),
    ).order_by('status')
    return render(request, 'admin_aggregate_report.html', {
        'monthly_totals': monthly,
        'status_totals': statuses,
    })


@staff_roles_required(StaffProfile.ADMINISTRATOR, StaffProfile.SUPERVISOR)
def admin_aggregate_report_csv(request):
    _audit(request.user, 'report.exported', 'aggregate_report', 'csv')
    response = HttpResponse(content_type='text/csv')
    response['Content-Disposition'] = 'attachment; filename="complaint-aggregates.csv"'
    writer = csv.writer(response)
    writer.writerow(['Measure', 'Period or status', 'Count'])
    monthly = (
        Complaint.objects
        .annotate(month=TruncMonth('created_at'))
        .values('month')
        .annotate(total=Count('pk'))
        .order_by('-month')[:12]
    )
    for row in monthly:
        writer.writerow(['Monthly complaints', row['month'].strftime('%Y-%m'), row['total']])
    for row in Complaint.objects.values('status').annotate(
        total=Count('pk'),
    ).order_by('status'):
        writer.writerow(['Status totals', row['status'], row['total']])
    return response


@staff_roles_required(
    StaffProfile.ADMINISTRATOR,
    StaffProfile.SUPERVISOR,
    StaffProfile.CASE_OFFICER,
)
def admin_notifications(request):
    _audit(request.user, 'staff.notifications_viewed', 'staff')
    notifications = StaffNotification.objects.filter(
        recipient=request.user,
    ).select_related('complaint')[:100]
    return render(request, 'admin_notifications.html', {
        'notifications': notifications,
    })


@staff_roles_required(
    StaffProfile.ADMINISTRATOR,
    StaffProfile.SUPERVISOR,
    StaffProfile.CASE_OFFICER,
)
@require_POST
def admin_mark_notification_read(request, notification_id):
    notification = get_object_or_404(
        StaffNotification,
        pk=notification_id,
        recipient=request.user,
    )
    if notification.read_at is None:
        notification.read_at = timezone.now()
        notification.save(update_fields=['read_at'])
    if notification.complaint_id:
        return redirect(
            'CopDesk:admin_complaint_detail',
            complaint_id=notification.complaint.complaint_id,
        )
    return redirect('CopDesk:admin_notifications')