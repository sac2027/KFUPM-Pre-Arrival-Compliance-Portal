"""Staff view of the records. Read-only: a signed declaration is evidence and is never edited by hand."""
from django.contrib import admin

from .models import OutboxEmail, Submission


class ReadOnlyAdmin(admin.ModelAdmin):
    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(Submission)
class SubmissionAdmin(ReadOnlyAdmin):
    list_display = ('reference_number', 'full_name', 'passport_last4', 'email', 'nationality', 'submitted_at', 'email_status')
    list_filter = ('email_status', 'nationality', 'signature_method')
    search_fields = ('reference_number', 'full_name', 'email', 'passport_last4')
    date_hierarchy = 'submitted_at'


@admin.register(OutboxEmail)
class OutboxEmailAdmin(ReadOnlyAdmin):
    list_display = ('created_at', 'to_address', 'subject', 'attachment_name')
    search_fields = ('to_address', 'subject')
