import secrets
from datetime import timedelta, date

from django.utils import timezone
from django.core.mail import send_mail
from django.contrib import messages
from django.contrib.auth import authenticate, login as auth_login, logout
from django.shortcuts import render, redirect
from django.db import models

from .models import Complaint, ComplaintOTP,ContactMessage
from .forms import ComplaintForm, ComplaintOTPForm,ComplaintStatusForm,ContactMessageForm,AdminLoginForm

from django.contrib.auth.decorators import login_required

from django.shortcuts import get_object_or_404
from .forms import ComplaintStatusUpdateForm

def home(request):
    return render(request,"home.html")

def about(request):
    return render(request,"about.html")


def file_complaint(request):

    if request.method == 'POST':

        action = request.POST.get('action')

        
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

                except Exception:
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

            except Exception:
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

                        except Exception:

                            messages.warning(
                                request,
                                f'Complaint registered successfully! '
                                f'Your Complaint ID is {complaint.complaint_id}. '
                                'Confirmation email could not be sent.'
                            )

                        return redirect('CopDesk:file_complaint')

            return render(
                request,
                'file_complaint.html',
                {
                    'form': ComplaintForm(initial=data),
                    'otp_form': otp_form,
                    'otp_sent': True
                }
            )

    form = ComplaintForm()

    return render(
        request,
        'file_complaint.html',
        {'form': form}
    )


def complaint_status(request):
    form = ComplaintStatusForm(request.GET or None)
    complaint = None
    searched = False

    if request.GET:
        searched = True

        if form.is_valid():
            reference = form.cleaned_data['reference']

            complaint = Complaint.objects.filter(
                complaint_id=reference
            ).first()

    return render(request, 'complaint_status.html', {
        'form': form,
        'complaint': complaint,
        'searched': searched
    })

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



def admin_login(request):
    if request.method == 'POST':
        form = AdminLoginForm(request.POST)

        if form.is_valid():
            username = form.cleaned_data['username']
            password = form.cleaned_data['password']

            user = authenticate(
                request,
                username=username,
                password=password
            )

            if user is not None and user.is_staff:
                auth_login(request, user)
                return redirect('CopDesk:admin_dashboard')

            messages.error(
                request,
                "Invalid credentials or you don't have admin access."
            )

    else:
        form = AdminLoginForm()

    return render(request, 'admin_login.html', {'form': form})



@login_required(login_url='CopDesk:admin_login')
def admin_dashboard(request):

    if not request.user.is_staff:
        logout(request)
        messages.error(request, "You don't have admin access.")
        return redirect('CopDesk:admin_login')

    total_complaints = Complaint.objects.count()

    pending_complaints = Complaint.objects.filter(
        status='Pending'
    ).count()

    in_progress_complaints = Complaint.objects.filter(
        status='In Progress'
    ).count()

    resolved_complaints = Complaint.objects.filter(
        status='Resolved'
    ).count()

    total_messages = ContactMessage.objects.count()

    unread_messages = ContactMessage.objects.filter(
        is_read=False
    ).count()

    context = {
        'total_complaints': total_complaints,
        'pending_complaints': pending_complaints,
        'in_progress_complaints': in_progress_complaints,
        'resolved_complaints': resolved_complaints,
        'total_messages': total_messages,
        'unread_messages': unread_messages,
    }

    return render(request, 'admin_dashboard.html', context)


@login_required(login_url='CopDesk:admin_login')
def admin_logout(request):
    if request.method == 'POST':
        logout(request)
        messages.success(request, "You have logged out successfully.")
        return redirect('CopDesk:admin_login')

    return redirect('CopDesk:admin_dashboard')



@login_required(login_url='CopDesk:admin_login')
def admin_complaints(request):

    if not request.user.is_staff:
        logout(request)
        messages.error(request, "You don't have admin access.")
        return redirect('CopDesk:admin_login')

    query = request.GET.get('search', '').strip()

    complaints = Complaint.objects.all().order_by('-created_at')

    if query:
        complaints = complaints.filter(
            models.Q(complaint_id__icontains=query) |
            models.Q(full_name__icontains=query) |
            models.Q(email__icontains=query) |
            models.Q(police_station__icontains=query)
        )

    return render(request, 'admin_complaints.html', {
        'complaints': complaints,
        'search_query': query
    })


@login_required(login_url='CopDesk:admin_login')
def admin_update_complaint_status(request, complaint_id):

    if not request.user.is_staff:
        logout(request)
        messages.error(request, "You don't have admin access.")
        return redirect('CopDesk:admin_login')

    complaint = get_object_or_404(
        Complaint,
        complaint_id=complaint_id
    )

    if request.method == 'POST':
        form = ComplaintStatusUpdateForm(
            request.POST,
            instance=complaint
        )

        if form.is_valid():
            form.save()
            messages.success(
                request,
                "Complaint status updated successfully!"
            )
        else:
            messages.error(
                request,
                "Unable to update complaint status."
            )

    return redirect('CopDesk:admin_complaints')


@login_required(login_url='CopDesk:admin_login')
def admin_contact_messages(request):

    if not request.user.is_staff:
        logout(request)
        messages.error(request, "You don't have admin access.")
        return redirect('CopDesk:admin_login')

    query = request.GET.get('search', '').strip()

    contact_messages = ContactMessage.objects.all().order_by('-created_at')

    if query:
        contact_messages = contact_messages.filter(
            models.Q(name__icontains=query) |
            models.Q(email__icontains=query) |
            models.Q(subject__icontains=query)
        )

    return render(request, 'admin_contact_messages.html', {
        'contact_messages': contact_messages,
        'search_query': query
    })

@login_required(login_url='CopDesk:admin_login')
def admin_view_message(request, message_id):

    if not request.user.is_staff:
        logout(request)
        messages.error(request, "You don't have admin access.")
        return redirect('CopDesk:admin_login')

    contact_message = get_object_or_404(
        ContactMessage,
        id=message_id
    )

    if not contact_message.is_read:
        contact_message.is_read = True
        contact_message.save(update_fields=['is_read'])

    return render(request, 'admin_view_message.html', {
        'contact_message': contact_message
    })