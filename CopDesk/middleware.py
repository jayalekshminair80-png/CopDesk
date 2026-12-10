from django.shortcuts import redirect


class StaffMFARequiredMiddleware:
    exempt_paths = {
        '/admin_login/',
        '/admin-mfa/setup/',
        '/admin-mfa/challenge/',
        '/admin-password/change/',
    }

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        user = getattr(request, 'user', None)
        if (
            user is not None
            and user.is_authenticated
            and user.is_staff
        ):
            if (
                request.session.get('staff_password_change_required')
                and request.path not in (
                    '/admin-password/change/',
                    '/admin_logout/',
                )
            ):
                return redirect('CopDesk:admin_password_change')
            if (
                not request.session.get('staff_mfa_verified')
                and request.path not in self.exempt_paths
            ):
                return redirect('CopDesk:admin_login')
        return self.get_response(request)
