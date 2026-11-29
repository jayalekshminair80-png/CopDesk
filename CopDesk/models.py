
from django.db import models
import uuid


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
    
    subject = models.CharField(max_length=200)

    description = models.TextField()

    status = models.CharField(
        max_length=20,
        choices=STATUS_CHOICES,
        default='Pending'
    )

    created_at = models.DateTimeField(auto_now_add=True)

    def save(self, *args, **kwargs):
        if not self.complaint_id:
            self.complaint_id = (
                "PC-" + uuid.uuid4().hex[:10].upper()
            )
        super().save(*args, **kwargs)

    def _str_(self):
        return self.complaint_id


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