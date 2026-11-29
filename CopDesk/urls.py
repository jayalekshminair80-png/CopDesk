from django.urls import path
from CopDesk import views
app_name='CopDesk'
urlpatterns = [
    path("",views.home,name='home'),
    path("about/",views.about,name='about'),
    path("filecomplaint/",views.file_complaint,name='file_complaint'),
    path("complaintstatus/",views.complaint_status,name='complaint_status'),
    path("contact/",views.contact,name='contact'),
    path('admin_dashboard/',views.admin_dashboard,name="admin_dashboard"),
    path('admin_login/',views.admin_login,name='admin_login'),
    path('admin_logout/',views.admin_logout,name='admin_logout'),
    path('admin_complaints/',views.admin_complaints,name='admin_complaints'),
    path('admin-update-complaint/<str:complaint_id>/',views.admin_update_complaint_status,name='admin_update_complaint_status'),
    path('admin_contact-messages/',views.admin_contact_messages,name='admin_contact_messages'),
    path('admin-view-message/<int:message_id>/',views.admin_view_message,name='admin_view_message'),

]