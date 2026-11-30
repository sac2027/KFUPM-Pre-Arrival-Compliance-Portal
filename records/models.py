"""Who signed, and the proof. Table and column names are the ones the Cloudflare D1 schema used."""
from django.db import models


class EmailStatus(models.TextChoices):
    PENDING = 'pending', 'Pending'
    SENT = 'sent', 'Sent'
    LOGGED = 'logged', 'Logged (not sent)'
    FAILED = 'failed', 'Failed'


class Submission(models.Model):
    """One row per signed declaration. Never holds a full passport number."""

    id = models.CharField(primary_key=True, max_length=36)
    reference_number = models.CharField(max_length=20, unique=True)
    full_name = models.CharField(max_length=200)
    passport_last4 = models.CharField(max_length=4)
    email = models.CharField(max_length=254, db_index=True)
    nationality = models.CharField(max_length=100, null=True, blank=True)
    locale = models.CharField(max_length=8, default='en')
    accepted_term_ids = models.TextField(help_text='JSON array: exactly the five term ids, in order.')
    signature_method = models.CharField(max_length=10)  # draw | upload
    signature_key = models.CharField(max_length=200)  # path in the documents storage
    pdf_key = models.CharField(max_length=200, null=True, blank=True)
    pdf_sha256 = models.CharField(max_length=64, null=True, blank=True)
    pdf_bytes = models.IntegerField(null=True, blank=True)
    submitted_at = models.DateTimeField(db_index=True)
    document_received_at = models.DateTimeField(null=True, blank=True)
    email_status = models.CharField(max_length=10, choices=EmailStatus.choices, default=EmailStatus.PENDING)
    email_message_id = models.CharField(max_length=200, null=True, blank=True)
    email_error = models.TextField(null=True, blank=True)
    email_sent_at = models.DateTimeField(null=True, blank=True)
    user_agent = models.CharField(max_length=300, null=True, blank=True)

    class Meta:
        db_table = 'submissions'
        ordering = ['-submitted_at']

    def __str__(self) -> str:
        return self.reference_number


class SignInSession(models.Model):
    """A verified sign-in. Lasts 30 minutes and records at most one submission."""

    sid = models.CharField(primary_key=True, max_length=36)
    passport_number = models.CharField(max_length=20)
    issued_at = models.DateTimeField()
    expires_at = models.DateTimeField()
    used_at = models.DateTimeField(null=True, blank=True)
    submission_id = models.CharField(max_length=36, null=True, blank=True)

    class Meta:
        db_table = 'sessions'


class VerifyAttempt(models.Model):
    """Sign-in throttling: one fixed-window failure counter per key ("p:<passport>" or "ip:<hash>")."""

    key = models.CharField(primary_key=True, max_length=100)
    window_start = models.BigIntegerField()  # unix seconds
    count = models.IntegerField()

    class Meta:
        db_table = 'verify_attempts'


class OutboxEmail(models.Model):
    """Emails written here instead of sent when EMAIL_MODE=log (local development and tests)."""

    id = models.AutoField(primary_key=True)
    submission_id = models.CharField(max_length=36, null=True, blank=True)
    to_address = models.CharField(max_length=254)
    from_address = models.CharField(max_length=254)
    reply_to = models.CharField(max_length=254, null=True, blank=True)
    bcc = models.CharField(max_length=254, null=True, blank=True)
    subject = models.CharField(max_length=300)
    text_body = models.TextField()
    attachment_name = models.CharField(max_length=200, null=True, blank=True)
    attachment_sha256 = models.CharField(max_length=64, null=True, blank=True)
    attachment_bytes = models.IntegerField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'outbox'
        verbose_name = 'outbox email'
