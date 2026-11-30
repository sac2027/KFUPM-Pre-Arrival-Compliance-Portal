from django.urls import path, re_path

from . import views

urlpatterns = [
    path('health', views.health),
    path('verify', views.verify),
    path('submissions', views.submissions),
    path('submissions/<str:submission_id>/document', views.document),
    path('submissions/<str:submission_id>/document.pdf', views.document_pdf),
    path('submissions/<str:submission_id>/resend-email', views.resend_email),
    re_path(r'^(?P<rest>.*)$', views.not_found),
]
