# SPDX-FileCopyrightText: Copyright (c) 2026 CARLOS Contributors
# SPDX-License-Identifier: AGPL-3.0-only

from django import forms
from django.core.validators import RegexValidator

from .models import Category
from .workflow import ACTIONS


class Correction(forms.Form):
    title = forms.CharField(max_length=255, label="Description")
    date = forms.DateField(widget=forms.DateInput(attrs={"type": "date"}), label="Observation date")


class Actual(forms.Form):
    mail = forms.ChoiceField(
        choices=[
            ("", "Not assessed"),
            ("Patient", "Patient correspondence"),
            ("Junk", "Junk fax"),
            ("Office", "Office correspondence"),
            ("Uncertain", "Uncertain or mixed"),
        ],
        label="Mail classification",
        required=False,
    )
    action = forms.ChoiceField(
        choices=[("", "Choose an outcome"), *ACTIONS.items()],
        label="Staff decision",
        help_text="Choose Hold if staff kept the original in intake, even if a provider also received it for review.",
    )
    chart = forms.CharField(
        required=False,
        max_length=60,
        label="Patient reference",
        help_text="Enter the verified patient for an assignment or a held fax sent for review.",
    )
    type = forms.CharField(required=False, max_length=60, label="Recorded type")
    title = forms.CharField(required=False, max_length=255, label="Description")
    date = forms.DateField(
        required=False, widget=forms.DateInput(attrs={"type": "date"}), label="Observation date"
    )
    provider = forms.CharField(
        required=False,
        max_length=60,
        label="Provider number",
        help_text="Enter the assigned provider or the clinician who received the held fax for review.",
    )
    recipients = forms.CharField(
        required=False,
        max_length=300,
        label="All recipient numbers",
        help_text="Include the main provider and any copies, separated by commas. Leave blank if unknown.",
    )
    no_delivery = forms.BooleanField(
        required=False,
        label="I verified that no provider received this held item",
    )
    queue = forms.ChoiceField(
        choices=[
            ("", "Unknown"),
            ("Provider inbox", "Provider inbox"),
            ("Completed", "Completed"),
            ("Retained", "Retained"),
        ],
        required=False,
    )
    reference = forms.CharField(
        max_length=100,
        label="Evidence reference",
        help_text="Use a receipt ID, without patient details.",
    )

    def clean(self):
        data = super().clean()
        if data.pop("no_delivery", False):
            if data.get("action") != "Hold" or data.get("provider") or data.get("recipients"):
                raise forms.ValidationError("Check the hold and its provider recipients.")
            # Preserve an observed empty list separately from unknown recipients.
            data["recipients"] = []
        return data

    def clean_recipients(self):
        raw = self.cleaned_data["recipients"]
        return sorted({s.strip() for s in raw.split(",") if s.strip()}) or None

    def clean_date(self):
        value = self.cleaned_data["date"]
        return value.isoformat() if value else None


class TypeForm(forms.ModelForm):
    key = forms.CharField(max_length=40, validators=[RegexValidator(r"^[a-z][a-z0-9_-]*$")])
    terms = forms.CharField(required=False, max_length=500)
    guidance = forms.CharField(max_length=500)

    class Meta:
        model = Category
        fields = ["key", "native", "label", "guidance", "terms", "enabled"]
