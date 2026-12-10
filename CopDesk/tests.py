from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.core import mail
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from smtplib import SMTPException
from datetime import timedelta
from unittest.mock import patch

import base64
import pyotp
from qrcode import make as make_qrcode

from .models import (
    AuditEvent,
    Complaint,
    ComplaintNote,
    ComplaintStatusHistory,
    PoliceStation,
    RetentionPolicy,
    StaffNotification,
    StaffProfile,
)


def force_mfa_verified_login(client, user, role=StaffProfile.ADMINISTRATOR):
    profile, _ = StaffProfile.objects.get_or_create(user=user)
    profile.role = role
    profile.save(update_fields=['role'])
    client.force_login(user)
    session = client.session
    session['staff_mfa_verified'] = True
    session.save()


class StationDirectoryTests(TestCase):
    def test_only_active_verified_stations_are_publicly_listed(self):
        public_station = PoliceStation.objects.create(
            name='Central Police Station',
            locality='Central',
            coverage_area='Central district',
            address='1 Main Road',
            is_active=True,
            is_verified=True,
        )
        PoliceStation.objects.create(
            name='Unverified Station',
            locality='Central',
            coverage_area='Central district',
            address='2 Main Road',
            is_active=True,
            is_verified=False,
        )
        PoliceStation.objects.create(
            name='Inactive Station',
            locality='Central',
            coverage_area='Central district',
            address='3 Main Road',
            is_active=False,
            is_verified=True,
        )

        response = self.client.get(
            reverse('CopDesk:station_directory'),
            {'q': 'Central'},
        )

        self.assertContains(response, public_station.name)
        self.assertNotContains(response, 'Unverified Station')
        self.assertNotContains(response, 'Inactive Station')


class ComplaintWorkflowTests(TestCase):
    def setUp(self):
        self.complaint = Complaint.objects.create(
            full_name='Private Citizen',
            email='private@example.com',
            phone='9876543210',
            incident_date='2026-01-02',
            locality='Central',
            police_station='Central Station',
            complaint_type='Public safety',
            subject='Sensitive subject line',
            description='Sensitive incident description that must remain private.',
        )
        ComplaintStatusHistory.objects.create(
            complaint=self.complaint,
            status=self.complaint.status,
        )

    def test_incomplete_complaint_draft_is_saved_and_restored_in_session(self):
        response = self.client.post(
            reverse('CopDesk:file_complaint'),
            {
                'action': 'save_draft',
                'full_name': 'Alex Example',
                'subject': 'Draft subject',
            },
        )

        self.assertRedirects(response, reverse('CopDesk:home'))
        self.assertEqual(
            self.client.session['complaint_draft']['full_name'],
            'Alex Example',
        )
        self.assertEqual(
            self.client.session['complaint_draft']['subject'],
            'Draft subject',
        )
        response = self.client.get(reverse('CopDesk:file_complaint'))
        self.assertContains(response, 'value="Alex Example"')
        self.assertContains(response, 'value="Draft subject"')

    def test_empty_complaint_draft_is_not_saved(self):
        response = self.client.post(
            reverse('CopDesk:file_complaint'),
            {'action': 'save_draft'},
        )

        self.assertRedirects(response, reverse('CopDesk:file_complaint'))
        self.assertNotIn('complaint_draft', self.client.session)

    def test_complaint_form_includes_local_kerala_district_picker(self):
        response = self.client.get(reverse('CopDesk:file_complaint'))

        self.assertContains(response, 'Locality or district')
        self.assertContains(response, 'kerala-district-select')
        self.assertContains(response, 'js/complaint-locality-map.js')
        self.assertContains(response, 'ODbL 1.0')

    def test_public_tracker_exposes_status_but_not_personal_or_incident_details(self):
        ComplaintNote.objects.create(
            complaint=self.complaint,
            note='Private staff-only note.',
        )
        response = self.client.get(
            reverse('CopDesk:complaint_status'),
            {'reference': self.complaint.complaint_id},
        )

        self.assertContains(response, self.complaint.complaint_id)
        self.assertContains(response, self.complaint.status)
        self.assertNotContains(response, 'Private Citizen')
        self.assertNotContains(response, 'private@example.com')
        self.assertNotContains(response, 'Sensitive subject line')
        self.assertNotContains(response, 'Sensitive incident description')
        self.assertNotContains(response, 'Private staff-only note.')

    def test_receipt_requires_same_browser_session_and_omits_personal_details(self):
        receipt_url = reverse('CopDesk:complaint_receipt')
        self.assertRedirects(
            self.client.get(receipt_url),
            reverse('CopDesk:file_complaint'),
        )

        session = self.client.session
        session['complaint_receipt_id'] = self.complaint.complaint_id
        session.save()
        response = self.client.get(receipt_url)

        self.assertContains(response, self.complaint.complaint_id)
        self.assertNotContains(response, 'Private Citizen')
        self.assertNotContains(response, 'private@example.com')

    @override_settings(EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend')
    def test_staff_case_update_records_history_private_note_and_email(self):
        station = PoliceStation.objects.create(
            name='Verified Station',
            locality='Central',
            coverage_area='Central district',
            address='1 Main Road',
            is_active=True,
            is_verified=True,
        )
        staff_user = get_user_model().objects.create_user(
            username='authorized-staff',
            password='test-password',
            is_staff=True,
        )
        force_mfa_verified_login(self.client, staff_user)

        response = self.client.post(
            reverse(
                'CopDesk:admin_complaint_detail',
                args=[self.complaint.complaint_id],
            ),
            {
                'status': 'In Progress',
                'assigned_station': station.pk,
                'internal_note': 'Internal follow-up requested.',
            },
        )

        self.assertRedirects(
            response,
            reverse(
                'CopDesk:admin_complaint_detail',
                args=[self.complaint.complaint_id],
            ),
        )
        self.complaint.refresh_from_db()
        self.assertEqual(self.complaint.status, 'In Progress')
        self.assertEqual(self.complaint.assigned_station, station)
        self.assertEqual(ComplaintStatusHistory.objects.filter(
            complaint=self.complaint
        ).count(), 2)
        self.assertTrue(ComplaintNote.objects.filter(
            complaint=self.complaint,
            note='Internal follow-up requested.',
            author=staff_user,
        ).exists())
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn(self.complaint.complaint_id, mail.outbox[0].body)
        self.assertNotIn(self.complaint.full_name, mail.outbox[0].body)
        list_response = self.client.get(reverse('CopDesk:admin_complaints'))
        self.assertContains(list_response, 'Under Review')

    def test_status_email_failure_keeps_update_and_surfaces_warning(self):
        staff_user = get_user_model().objects.create_user(
            username='authorized-staff',
            password='test-password',
            is_staff=True,
        )
        force_mfa_verified_login(self.client, staff_user)

        with self.assertLogs('CopDesk.views', level='ERROR'):
            with patch('CopDesk.views.send_mail', side_effect=SMTPException('mail unavailable')):
                response = self.client.post(
                    reverse(
                        'CopDesk:admin_update_complaint_status',
                        args=[self.complaint.complaint_id],
                    ),
                    {'status': 'Under Review'},
                    follow=True,
                )

        self.complaint.refresh_from_db()
        self.assertEqual(self.complaint.status, 'Under Review')
        self.assertContains(response, 'email notification could not be sent')
        self.assertEqual(
            ComplaintStatusHistory.objects.filter(complaint=self.complaint).count(),
            2,
        )

    def test_public_pages_offer_staff_login_and_privacy_notice(self):
        response = self.client.get(reverse('CopDesk:home'))
        self.assertContains(response, reverse('CopDesk:admin_login'))
        self.assertContains(response, 'Admin sign in')

        response = self.client.get(reverse('CopDesk:privacy'))
        self.assertContains(response, 'No authorized retention period has been defined')

    def test_staff_login_shows_new_brand_and_sign_in_form(self):
        response = self.client.get(reverse('CopDesk:admin_login'))

        self.assertContains(response, 'Welcome to your staff workspace.')
        self.assertContains(response, 'Sign in to staff portal')
        self.assertContains(response, 'images/policeconnect-mark.svg')
        self.assertContains(response, 'pc-back-button')


class AdminNavigationTests(TestCase):
    def setUp(self):
        self.staff_user = get_user_model().objects.create_user(
            username='authorized-staff',
            password='test-password',
            is_staff=True,
        )
        StaffProfile.objects.create(
            user=self.staff_user,
            role=StaffProfile.ADMINISTRATOR,
        )

    def test_staff_navigation_offers_post_logout(self):
        force_mfa_verified_login(self.client, self.staff_user)

        response = self.client.get(reverse('CopDesk:home'))

        self.assertContains(response, 'Sign out')
        self.assertContains(response, reverse('CopDesk:admin_logout'))
        self.assertNotContains(response, 'Admin sign in')

    def test_post_logout_clears_staff_session_and_get_is_rejected(self):
        force_mfa_verified_login(self.client, self.staff_user)

        self.assertEqual(
            self.client.get(reverse('CopDesk:admin_logout')).status_code,
            405,
        )
        response = self.client.post(reverse('CopDesk:admin_logout'))

        self.assertRedirects(response, reverse('CopDesk:admin_login'))
        self.assertNotIn('_auth_user_id', self.client.session)


class StaffSecurityAndAdminFeatureTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(
            username='mfa-staff',
            email='staff@example.com',
            password='test-password',
            is_staff=True,
        )
        self.profile = StaffProfile.objects.create(
            user=self.user,
            role=StaffProfile.ADMINISTRATOR,
        )
        self.complaint = Complaint.objects.create(
            full_name='Aggregate Test Citizen',
            email='citizen@example.com',
            phone='9876543210',
            incident_date='2026-01-02',
            locality='Central',
            police_station='Central Station',
            complaint_type='Public safety',
            subject='Private aggregate test',
            description='A private complaint narrative used only for tests.',
        )

    def test_staff_login_requires_mfa_and_recovery_codes_are_one_time(self):
        login_response = self.client.post(
            reverse('CopDesk:admin_login'),
            {'username': self.user.username, 'password': 'test-password'},
        )
        self.assertRedirects(
            login_response,
            reverse('CopDesk:admin_mfa_setup'),
            fetch_redirect_response=False,
        )
        self.assertNotIn('_auth_user_id', self.client.session)

        secret = self.client.session['pending_totp_secret']
        with patch(
            'CopDesk.views.qrcode.make',
            wraps=make_qrcode,
        ) as make_qr:
            setup_response = self.client.get(reverse('CopDesk:admin_mfa_setup'))
        expected_uri = pyotp.TOTP(secret).provisioning_uri(
            name=self.user.email or self.user.get_username(),
            issuer_name='PoliceConnect staff',
        )
        self.assertEqual(make_qr.call_args.args[0], expected_uri)
        self.assertContains(setup_response, 'Authenticator setup QR code')
        self.assertNotContains(setup_response, secret)
        qr_svg = base64.b64decode(
            setup_response.context['qr_code_data']
        ).decode('utf-8')
        self.assertIn('<svg', qr_svg)
        self.assertIn('id="qr-path"', qr_svg)
        setup_code = pyotp.TOTP(secret).now()
        setup_response = self.client.post(
            reverse('CopDesk:admin_mfa_setup'),
            {'code': setup_code},
        )
        self.assertTemplateUsed(setup_response, 'admin_mfa_recovery_codes.html')
        recovery_code = setup_response.context['recovery_codes'][0]
        self.profile.refresh_from_db()
        self.assertTrue(self.profile.totp_enabled)
        self.assertNotIn(secret, self.profile.encrypted_totp_secret)
        self.assertEqual(len(self.profile.recovery_code_hashes), 10)

        self.client.post(reverse('CopDesk:admin_logout'))
        login_response = self.client.post(
            reverse('CopDesk:admin_login'),
            {'username': self.user.username, 'password': 'test-password'},
        )
        self.assertRedirects(
            login_response,
            reverse('CopDesk:admin_mfa_challenge'),
            fetch_redirect_response=False,
        )
        replay_response = self.client.post(
            reverse('CopDesk:admin_mfa_challenge'),
            {'code': setup_code},
        )
        self.assertContains(replay_response, 'That code is not valid.')
        self.assertNotIn('_auth_user_id', self.client.session)

        recovery_response = self.client.post(
            reverse('CopDesk:admin_mfa_challenge'),
            {'code': recovery_code},
        )
        self.assertRedirects(
            recovery_response,
            reverse('CopDesk:admin_dashboard'),
            fetch_redirect_response=False,
        )
        self.profile.refresh_from_db()
        self.assertEqual(len(self.profile.recovery_code_hashes), 9)

    def test_authenticator_setup_locks_after_five_invalid_codes(self):
        self.client.post(
            reverse('CopDesk:admin_login'),
            {'username': self.user.username, 'password': 'test-password'},
        )

        for _ in range(5):
            response = self.client.post(
                reverse('CopDesk:admin_mfa_setup'),
                {'code': '000000'},
            )

        self.assertRedirects(
            response,
            reverse('CopDesk:admin_login'),
            fetch_redirect_response=False,
        )
        self.assertNotIn('pending_totp_secret', self.client.session)
        self.assertNotIn('_auth_user_id', self.client.session)

    def test_case_officer_only_sees_and_opens_assigned_complaints(self):
        officer = get_user_model().objects.create_user(
            username='case-officer',
            password='test-password',
            is_staff=True,
        )
        StaffProfile.objects.create(
            user=officer,
            role=StaffProfile.CASE_OFFICER,
        )
        assigned = Complaint.objects.create(
            full_name='Assigned Citizen',
            email='assigned@example.com',
            phone='9876543210',
            incident_date='2026-01-02',
            locality='North',
            police_station='North Station',
            complaint_type='Public safety',
            subject='Assigned case',
            description='A private complaint narrative used only for tests.',
            assigned_officer=officer,
        )
        force_mfa_verified_login(
            self.client,
            officer,
            role=StaffProfile.CASE_OFFICER,
        )

        queue_response = self.client.get(reverse('CopDesk:admin_complaints'))
        self.assertContains(queue_response, assigned.complaint_id)
        self.assertNotContains(queue_response, self.complaint.complaint_id)
        forbidden_case = self.client.get(reverse(
            'CopDesk:admin_complaint_detail',
            args=[self.complaint.complaint_id],
        ))
        self.assertEqual(forbidden_case.status_code, 404)
        self.assertEqual(
            self.client.get(reverse('CopDesk:admin_aggregate_report')).status_code,
            302,
        )

    def test_aggregate_csv_contains_grouped_totals_only_and_is_audited(self):
        force_mfa_verified_login(self.client, self.user)

        response = self.client.get(reverse('CopDesk:admin_aggregate_report_csv'))

        self.assertEqual(response.status_code, 200, response.get('Location'))
        self.assertEqual(response['Content-Type'], 'text/csv')
        self.assertIn('Status totals', response.content.decode())
        self.assertNotIn(self.complaint.complaint_id, response.content.decode())
        self.assertNotIn(self.complaint.email, response.content.decode())
        self.assertNotIn(self.complaint.subject, response.content.decode())
        self.assertTrue(AuditEvent.objects.filter(
            actor=self.user,
            action='report.exported',
        ).exists())

    def test_retention_page_discloses_deletion_is_disabled(self):
        force_mfa_verified_login(self.client, self.user)

        response = self.client.get(reverse('CopDesk:admin_retention_status'))

        self.assertEqual(response.status_code, 200, response.get('Location'))
        self.assertContains(response, 'Automatic deletion is disabled')
        self.assertEqual(Complaint.objects.count(), 1)

    def test_administrator_can_record_retention_policy(self):
        force_mfa_verified_login(self.client, self.user)

        response = self.client.post(
            reverse('CopDesk:admin_retention_status'),
            {
                'complaint_retention_days': '365',
                'audit_retention_days': '730',
                'approving_authority': 'State Data Protection Office',
            },
        )

        self.assertRedirects(
            response,
            reverse('CopDesk:admin_retention_status'),
            fetch_redirect_response=False,
        )
        policy = RetentionPolicy.objects.get()
        self.assertEqual(policy.complaint_retention_days, 365)
        self.assertEqual(policy.audit_retention_days, 730)
        self.assertEqual(policy.approving_authority, 'State Data Protection Office')
        self.assertEqual(policy.approved_by, self.user)
        self.assertIsNotNone(policy.approved_at)
        self.assertTrue(AuditEvent.objects.filter(
            actor=self.user,
            action='retention_policy.approved',
        ).exists())

    def test_queue_status_station_and_follow_up_filters(self):
        station = PoliceStation.objects.create(
            name='North Precinct',
            locality='North',
            coverage_area='North area',
            address='2 Main Road',
            is_active=True,
            is_verified=True,
        )
        overdue = Complaint.objects.create(
            full_name='Overdue Citizen',
            email='overdue@example.com',
            phone='9876543210',
            incident_date='2026-01-02',
            locality='North',
            police_station='North Precinct',
            complaint_type='Public safety',
            subject='Overdue case',
            description='A private complaint narrative used only for tests.',
            status='In Progress',
            assigned_station=station,
        )
        Complaint.objects.filter(pk=overdue.pk).update(
            created_at=timezone.now() - timedelta(days=20),
        )
        force_mfa_verified_login(self.client, self.user)

        filtered_response = self.client.get(
            reverse('CopDesk:admin_complaints'),
            {'status': 'In Progress', 'station': station.pk, 'follow_up': 'yes'},
        )

        self.assertContains(filtered_response, overdue.complaint_id)
        self.assertNotContains(filtered_response, self.complaint.complaint_id)
        self.assertContains(filtered_response, 'Follow up')

    def test_last_administrator_cannot_demote_themselves(self):
        force_mfa_verified_login(self.client, self.user)

        response = self.client.post(
            reverse('CopDesk:admin_staff_roles'),
            {'staff_user': self.user.pk, 'role': StaffProfile.SUPERVISOR},
        )

        self.assertEqual(response.status_code, 200)
        self.profile.refresh_from_db()
        self.assertEqual(self.profile.role, StaffProfile.ADMINISTRATOR)
        self.assertContains(response, 'At least one administrator account must remain')

    def test_admin_can_create_staff_with_forced_password_change_and_mfa(self):
        force_mfa_verified_login(self.client, self.user)

        response = self.client.post(
            reverse('CopDesk:admin_add_staff'),
            {
                'username': 'new-officer',
                'email': 'new-officer@example.com',
                'role': StaffProfile.CASE_OFFICER,
            },
        )

        self.assertEqual(response.status_code, 200)
        temporary_password = response.context['temporary_password']
        self.assertEqual(len(temporary_password), 8)
        self.assertContains(response, 'It is shown only once')
        new_user = get_user_model().objects.get(username='new-officer')
        new_profile = StaffProfile.objects.get(user=new_user)
        self.assertTrue(new_user.is_staff)
        self.assertFalse(new_user.is_superuser)
        self.assertTrue(new_user.check_password(temporary_password))
        self.assertEqual(new_profile.role, StaffProfile.CASE_OFFICER)
        self.assertTrue(new_profile.must_change_password)

        self.client.post(reverse('CopDesk:admin_logout'))
        login_response = self.client.post(
            reverse('CopDesk:admin_login'),
            {'username': new_user.username, 'password': temporary_password},
        )
        self.assertRedirects(
            login_response,
            reverse('CopDesk:admin_password_change'),
            fetch_redirect_response=False,
        )
        self.assertRedirects(
            self.client.get(reverse('CopDesk:admin_dashboard')),
            reverse('CopDesk:admin_password_change'),
            fetch_redirect_response=False,
        )

        change_response = self.client.post(
            reverse('CopDesk:admin_password_change'),
            {
                'old_password': temporary_password,
                'new_password1': 'Citizen-safe-Password-9304!',
                'new_password2': 'Citizen-safe-Password-9304!',
            },
        )
        self.assertRedirects(
            change_response,
            reverse('CopDesk:admin_mfa_setup'),
            fetch_redirect_response=False,
        )
        new_user.refresh_from_db()
        new_profile.refresh_from_db()
        self.assertTrue(new_user.check_password('Citizen-safe-Password-9304!'))
        self.assertFalse(new_profile.must_change_password)
        self.assertNotIn('staff_mfa_verified', self.client.session)

    def test_only_administrators_can_open_staff_creation_page(self):
        supervisor = get_user_model().objects.create_user(
            username='supervisor',
            password='test-password',
            is_staff=True,
        )
        StaffProfile.objects.create(
            user=supervisor,
            role=StaffProfile.SUPERVISOR,
        )
        force_mfa_verified_login(
            self.client,
            supervisor,
            role=StaffProfile.SUPERVISOR,
        )

        response = self.client.get(reverse('CopDesk:admin_add_staff'))

        self.assertRedirects(
            response,
            reverse('CopDesk:admin_dashboard'),
            fetch_redirect_response=False,
        )

    def test_staff_notifications_are_generic_and_do_not_include_case_narrative(self):
        supervisor = get_user_model().objects.create_user(
            username='supervisor',
            email='supervisor@example.com',
            password='test-password',
            is_staff=True,
        )
        StaffProfile.objects.create(
            user=supervisor,
            role=StaffProfile.SUPERVISOR,
        )
        force_mfa_verified_login(self.client, self.user)

        with override_settings(EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend'):
            response = self.client.post(
                reverse(
                    'CopDesk:admin_complaint_detail',
                    args=[self.complaint.complaint_id],
                ),
                {
                    'status': 'Under Review',
                    'assigned_station': '',
                    'internal_note': '',
                },
            )

        self.assertRedirects(
            response,
            reverse(
                'CopDesk:admin_complaint_detail',
                args=[self.complaint.complaint_id],
            ),
            fetch_redirect_response=False,
        )
        notification = StaffNotification.objects.get(recipient=supervisor)
        self.assertIn(self.complaint.complaint_id, notification.message)
        staff_email = next(
            message for message in mail.outbox
            if supervisor.email in message.to
        )
        self.assertNotIn(self.complaint.full_name, staff_email.body)
        self.assertNotIn(self.complaint.description, staff_email.body)
        self.assertNotIn(self.complaint.complaint_id, staff_email.body)

    def test_audit_events_cannot_be_modified_or_deleted(self):
        event = AuditEvent.objects.create(
            actor=self.user,
            action='test.event',
            target_type='test',
        )

        event.action = 'changed.event'
        with self.assertRaises(ValidationError):
            event.save()
        with self.assertRaises(ValidationError):
            event.delete()
