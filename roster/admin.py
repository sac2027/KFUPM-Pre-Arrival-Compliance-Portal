from django.contrib import admin

from .models import Student


@admin.register(Student)
class StudentAdmin(admin.ModelAdmin):
    list_display = ('full_name', 'passport_number', 'email', 'nationality', 'program', 'intake_term', 'status')
    list_filter = ('status', 'intake_term', 'nationality')
    search_fields = ('full_name', 'passport_number', 'email')
    readonly_fields = ('created_at', 'updated_at')
