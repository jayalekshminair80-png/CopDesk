from django.shortcuts import render

def home(request):
    return render(request,"home.html")

def about(request):
    return render(request,"about.html")

def file_complaint(request):
    return render(request,"file_complaint.html")

def complaint_status(request):
    return render(request,"complaint_status.html")

def contact(request):
    return render(request,"contact.html")