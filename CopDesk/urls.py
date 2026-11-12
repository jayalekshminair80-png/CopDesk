from django.urls import path
from CopDesk import views
app_name='CopDesk'
urlpatterns = [
    path("",views.home,name='home'),
    path("about/",views.about,name='about'),
    path("filecomplaint/",views.file_complaint,name='file_complaint'),
    path("complaintstatus/",views.complaint_status,name='complaint_status'),
    path("contact/",views.contact,name='contact')
]