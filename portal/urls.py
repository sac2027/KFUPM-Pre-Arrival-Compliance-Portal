from django.conf import settings
from django.contrib import admin
from django.urls import include, path, re_path

from . import views

admin.site.site_header = 'KFUPM Pre-Arrival Compliance: staff'
admin.site.site_title = 'PACF staff'
admin.site.index_title = 'Roster and signed declarations'

urlpatterns = [
    path('api/', include('records.urls')),
    path(settings.ADMIN_URL, admin.site.urls),
    re_path(r'^(?P<path>(?!api/|static/).*)$', views.spa),
]
