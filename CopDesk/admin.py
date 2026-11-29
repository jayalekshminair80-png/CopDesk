from django.contrib import admin
from .models import Complaint,ContactMessage

@admin.register(Complaint)
class ComplaintAdmin(admin.ModelAdmin):
    list_display = (
        'complaint_id',
        'full_name',
        'complaint_type',
        'police_station',
        'status',
        'created_at',
    )

    search_fields = (
        'complaint_id',
        'full_name',
        'email',
        'phone',
    )

    list_filter = (
        'status',
        'complaint_type',
        'police_station',
        'created_at',
    )

    readonly_fields = (
        'complaint_id',
        'created_at',
    )


@admin.register(ContactMessage)
class ContactMessageAdmin(admin.ModelAdmin):

    list_display = (
        'name',
        'email',
        'subject',
        'is_read',
        'created_at',
    )

    search_fields = (
        'name',
        'email',
        'subject',
        'message',
    )

    list_filter = (
        'is_read',
        'created_at',
    )

    readonly_fields = ('created_at',)