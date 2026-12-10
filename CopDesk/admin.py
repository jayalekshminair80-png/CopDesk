from django.contrib import admin
from .admin_site import admin_site
from .models import (
    Complaint,
    ComplaintNote,
    ComplaintStatusHistory,
    ContactMessage,
    PoliceStation,
)


@admin.register(PoliceStation, site=admin_site)
class PoliceStationAdmin(admin.ModelAdmin):
    list_display = ('name', 'locality', 'is_verified', 'is_active')
    list_filter = ('is_verified', 'is_active', 'locality')
    search_fields = ('name', 'locality', 'coverage_area', 'address')

@admin.register(Complaint, site=admin_site)
class ComplaintAdmin(admin.ModelAdmin):
    list_display = (
        'complaint_id',
        'full_name',
        'complaint_type',
        'police_station',
        'assigned_station',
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
        'assigned_station__name',
        'created_at',
        'updated_at',
    )

    readonly_fields = ('complaint_id', 'status', 'created_at', 'updated_at')


@admin.register(ComplaintStatusHistory, site=admin_site)
class ComplaintStatusHistoryAdmin(admin.ModelAdmin):
    list_display = ('complaint', 'previous_status', 'status', 'changed_by', 'created_at')
    list_filter = ('status', 'created_at')
    search_fields = ('complaint__complaint_id', 'complaint__email')
    readonly_fields = ('complaint', 'previous_status', 'status', 'changed_by', 'created_at')

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False


@admin.register(ComplaintNote, site=admin_site)
class ComplaintNoteAdmin(admin.ModelAdmin):
    list_display = ('complaint', 'author', 'created_at')
    search_fields = ('complaint__complaint_id', 'note')
    readonly_fields = ('complaint', 'author', 'note', 'created_at')

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False


@admin.register(ContactMessage, site=admin_site)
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