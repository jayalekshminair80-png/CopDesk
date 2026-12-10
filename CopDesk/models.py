
from django.db import models
from django.conf import settings
from django.core.exceptions import ValidationError
from django.utils import timezone
import uuid


class PoliceStation(models.Model):
    name = models.CharField(max_length=150)
    locality = models.CharField(max_length=100)
    coverage_area = models.CharField(max_length=500)
    address = models.TextField()
    phone = models.CharField(max_length=20, blank=True)
    email = models.EmailField(blank=True)
    is_active = models.BooleanField(default=True)
    is_verified = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ('locality', 'name')

    def __str__(self):
        return f'{self.name} — {self.locality}'


class Complaint(models.Model):

    STATUS_CHOICES = [
        ('Pending', 'Pending'),
        ('Under Review', 'Under Review'),
        ('In Progress', 'In Progress'),
        ('Resolved', 'Resolved'),
    ]

    complaint_id = models.CharField(
        max_length=20,
        unique=True,
        editable=False
    )

    full_name = models.CharField(max_length=100)

    email = models.EmailField()

    phone = models.CharField(max_length=15)

    incident_date=models.DateField()

    locality = models.CharField(max_length=100)

    police_station = models.CharField(max_length=100)

    complaint_type = models.CharField(max_length=100)

    assigned_station = models.ForeignKey(
        PoliceStation,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='assigned_complaints'
    )
    assigned_officer = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='assigned_complaints'
    )
    
    subject = models.CharField(max_length=200)

    description = models.TextField()

    status = models.CharField(
        max_length=20,
        choices=STATUS_CHOICES,
        default='Pending'
    )

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def save(self, *args, **kwargs):
        if not self.complaint_id:
            self.complaint_id = (
                "PC-" + uuid.uuid4().hex[:10].upper()
            )
        super().save(*args, **kwargs)

    def __str__(self):
        return self.complaint_id


class ComplaintStatusHistory(models.Model):
    complaint = models.ForeignKey(
        Complaint,
        on_delete=models.CASCADE,
        related_name='status_history'
    )
    previous_status = models.CharField(max_length=20, blank=True)
    status = models.CharField(max_length=20, choices=Complaint.STATUS_CHOICES)
    changed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='complaint_status_changes'
    )
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ('created_at', 'id')
        verbose_name_plural = 'complaint status histories'

    def __str__(self):
        return f'{self.complaint.complaint_id}: {self.status}'


class ComplaintNote(models.Model):
    complaint = models.ForeignKey(
        Complaint,
        on_delete=models.CASCADE,
        related_name='internal_notes'
    )
    author = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='complaint_notes'
    )
    note = models.TextField(max_length=2000)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ('-created_at',)

    def __str__(self):
        return f'Note for {self.complaint.complaint_id}'


class ComplaintOTP(models.Model):

    email = models.EmailField()

    otp = models.CharField(max_length=6)

    created_at = models.DateTimeField(auto_now_add=True)

    attempts = models.PositiveIntegerField(default=0)

    is_verified = models.BooleanField(default=False)

    def _str_(self):
        return self.email



class ContactMessage(models.Model):
    name = models.CharField(max_length=100)
    email = models.EmailField()
    subject = models.CharField(max_length=150)
    message = models.TextField(max_length=3000)
    created_at = models.DateTimeField(auto_now_add=True)
    is_read = models.BooleanField(default=False)

    def _str_(self):
        return self.subject


class StaffProfile(models.Model):
    ADMINISTRATOR = 'administrator'
    SUPERVISOR = 'supervisor'
    CASE_OFFICER = 'case_officer'
    ROLE_CHOICES = (
        (ADMINISTRATOR, 'Administrator'),
        (SUPERVISOR, 'Supervisor'),
        (CASE_OFFICER, 'Case officer'),
    )

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='staff_profile',
    )
    role = models.CharField(
        max_length=20,
        choices=ROLE_CHOICES,
        default=CASE_OFFICER,
    )
    must_change_password = models.BooleanField(default=False)
    encrypted_totp_secret = models.TextField(blank=True)
    totp_enabled = models.BooleanField(default=False)
    recovery_code_hashes = models.JSONField(default=list, blank=True)
    last_totp_counter = models.PositiveBigIntegerField(null=True, blank=True)

    def __str__(self):
        return f'{self.user.username} ({self.role})'


class RetentionPolicy(models.Model):
    complaint_retention_days = models.PositiveIntegerField()
    audit_retention_days = models.PositiveIntegerField()
    approving_authority = models.CharField(max_length=200)
    approved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='approved_retention_policies',
    )
    approved_at = models.DateTimeField(null=True, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return 'PoliceConnect retention policy'


class AuditEvent(models.Model):
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='policeconnect_audit_events',
    )
    action = models.CharField(max_length=80)
    target_type = models.CharField(max_length=40, blank=True)
    target_id = models.CharField(max_length=80, blank=True)
    metadata = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ('-created_at', '-pk')

    def save(self, *args, **kwargs):
        if self.pk and type(self).objects.filter(pk=self.pk).exists():
            raise ValidationError('Audit events are append-only.')
        super().save(*args, **kwargs)

    def delete(self, using=None, keep_parents=False):
        del using, keep_parents
        raise ValidationError('Audit events are append-only.')


class StaffNotification(models.Model):
    recipient = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='policeconnect_notifications',
    )
    complaint = models.ForeignKey(
        Complaint,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='staff_notifications',
    )
    message = models.CharField(max_length=200)
    created_at = models.DateTimeField(auto_now_add=True)
    read_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ('-created_at', '-pk')