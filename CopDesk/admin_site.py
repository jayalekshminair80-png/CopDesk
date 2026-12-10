from django.contrib.admin import AdminSite


class PoliceConnectAdminSite(AdminSite):
    def has_permission(self, request):
        return (
            request.user.is_active
            and request.user.is_staff
            and request.user.is_superuser
            and request.session.get('staff_mfa_verified', False)
        )


admin_site = PoliceConnectAdminSite()
