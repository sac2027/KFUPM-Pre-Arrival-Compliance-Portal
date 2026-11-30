from django.db import models


class Student(models.Model):
    """Who may sign. Keyed by passport number: KFUPM has no student ID or university email before arrival."""

    class Status(models.TextChoices):
        ACTIVE = 'active', 'Active'
        WITHDRAWN = 'withdrawn', 'Withdrawn'

    passport_number = models.CharField(primary_key=True, max_length=20, help_text='Upper-case letters and digits only.')
    full_name = models.CharField(max_length=200, help_text='As printed in the passport.')
    email = models.CharField(max_length=254, db_index=True, help_text="The student's own address: where the PDF is sent.")
    nationality = models.CharField(max_length=100, null=True, blank=True)
    program = models.CharField(max_length=200, null=True, blank=True)
    intake_term = models.CharField(max_length=100, null=True, blank=True)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.ACTIVE)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'students'
        ordering = ['full_name']

    def __str__(self) -> str:
        return f'{self.full_name} ({self.passport_number[-4:]})'

    def save(self, *args, **kwargs):
        from .matching import normalise_email, normalise_passport

        self.passport_number = normalise_passport(self.passport_number)
        self.email = normalise_email(self.email)
        self.full_name = ' '.join(self.full_name.split())
        super().save(*args, **kwargs)
