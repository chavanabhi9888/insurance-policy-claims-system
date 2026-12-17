"""Input shape only; every business rule stays in the services."""

from django import forms
from django.utils import timezone

from apps.accounts.models import aadhaar_last4_validator, pincode_validator
from apps.claims.models import DocumentType

DATE = forms.DateInput(attrs={"type": "date"})


def _text(**attrs):
    """A text box with browser hints: autofill, mobile keyboard, example."""
    return forms.TextInput(attrs=attrs)


EMAIL = forms.EmailInput(attrs={"autocomplete": "email"})
ADDONS = {
    "motor": [
        ("ZERO_DEP", "Zero depreciation"),
        ("ENGINE_PROTECT", "Engine protect"),
        ("RSA", "Roadside help"),
    ],
    "health": [("CRITICAL_ILLNESS", "Critical illness"), ("HOSPITAL_CASH", "Daily hospital cash")],
}


class LoginForm(forms.Form):
    email = forms.EmailField(widget=EMAIL)
    password = forms.CharField(widget=forms.PasswordInput(attrs={"autocomplete": "current-password"}))


class RegisterForm(forms.Form):
    full_name = forms.CharField(max_length=150, label="Your name", widget=_text(autocomplete="name"))
    email = forms.EmailField(widget=EMAIL)
    phone = forms.CharField(
        max_length=15,
        required=False,
        label="Mobile number",
        widget=_text(autocomplete="tel", inputmode="tel"),
    )
    password = forms.CharField(
        widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}),
        help_text="At least 10 characters.",
    )


class KYCForm(forms.Form):
    pan = forms.RegexField(
        r"^[A-Za-z]{5}[0-9]{4}[A-Za-z]$",
        label="PAN",
        help_text="Like ABCDE1234F",
        widget=_text(**{"class": "upper", "maxlength": 10}),
    )
    aadhaar_last4 = forms.CharField(
        label="Last 4 digits of Aadhaar",
        validators=[aadhaar_last4_validator],
        widget=_text(inputmode="numeric", maxlength=4),
    )
    date_of_birth = forms.DateField(widget=DATE)
    address = forms.CharField(max_length=255, widget=_text(autocomplete="street-address"))
    city = forms.CharField(max_length=80)
    pincode = forms.CharField(
        label="PIN code",
        validators=[pincode_validator],
        widget=_text(inputmode="numeric", maxlength=6, autocomplete="postal-code"),
    )


class _QuoteForm(forms.Form):
    customer_email = forms.EmailField(required=False, label="Customer's email")

    def __init__(self, *args, selling=False, **kwargs):
        super().__init__(*args, **kwargs)
        if not selling:
            del self.fields["customer_email"]


class MotorQuoteForm(_QuoteForm):
    registration_number = forms.RegexField(
        r"^[A-Za-z]{2}[0-9]{1,2}[A-Za-z]{0,3}[0-9]{4}$",
        label="Vehicle number",
        help_text="Like MH12AB1234",
        widget=_text(**{"class": "upper"}),
    )
    make_model = forms.CharField(max_length=80, label="Make and model")
    ex_showroom_price = forms.DecimalField(min_value=50000, decimal_places=2, label="Price when new (₹)")
    engine_cc = forms.IntegerField(min_value=50, max_value=8000, label="Engine size (cc)", initial=1197)
    registration_date = forms.DateField(widget=DATE, label="First registered on")
    city = forms.CharField(max_length=80)
    ncb_years = forms.IntegerField(min_value=0, max_value=20, initial=0, label="Claim-free years")
    addons = forms.MultipleChoiceField(
        choices=ADDONS["motor"], required=False, widget=forms.CheckboxSelectMultiple, label="Extra cover"
    )

    def inputs(self) -> dict:
        data = {k: v for k, v in self.cleaned_data.items() if k != "customer_email"}
        data["registration_number"] = data["registration_number"].upper()
        return data


class HealthQuoteForm(_QuoteForm):
    RELATIONS = [("self", "You"), ("spouse", "Spouse"), ("child", "Child"), ("parent", "Parent")]
    MEMBER_ROWS = 4

    sum_insured = forms.ChoiceField(
        label="Cover amount",
        choices=[
            ("300000", "₹3 lakh"),
            ("500000", "₹5 lakh"),
            ("1000000", "₹10 lakh"),
            ("2500000", "₹25 lakh"),
        ],
        initial="500000",
    )
    city = forms.CharField(max_length=80)
    addons = forms.MultipleChoiceField(
        choices=ADDONS["health"], required=False, widget=forms.CheckboxSelectMultiple, label="Extra cover"
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for i in range(self.MEMBER_ROWS):
            first = i == 0
            self.fields[f"name_{i}"] = forms.CharField(max_length=100, required=first, label="Name")
            self.fields[f"relation_{i}"] = forms.ChoiceField(
                choices=self.RELATIONS, label="Relation", initial=self.RELATIONS[i][0], required=first
            )
            self.fields[f"dob_{i}"] = forms.DateField(widget=DATE, required=first, label="Date of birth")

    def member_rows(self):
        return [[self[f"name_{i}"], self[f"relation_{i}"], self[f"dob_{i}"]] for i in range(self.MEMBER_ROWS)]

    def clean(self):
        data = super().clean()
        for i in range(1, self.MEMBER_ROWS):
            if bool(data.get(f"name_{i}")) != bool(data.get(f"dob_{i}")):
                self.add_error(
                    None, f"Person {i + 1}: give both a name and a date of birth, or leave both empty."
                )
        return data

    def inputs(self) -> dict:
        data = self.cleaned_data
        members = [
            {"name": data[f"name_{i}"], "relation": data[f"relation_{i}"], "date_of_birth": data[f"dob_{i}"]}
            for i in range(self.MEMBER_ROWS)
            if data.get(f"name_{i}")
        ]
        return {
            "members": members,
            "sum_insured": data["sum_insured"],
            "city": data["city"],
            "addons": data["addons"],
        }


class ProposalForm(forms.Form):
    start_date = forms.DateField(widget=DATE, label="Cover starts on")
    nominee_name = forms.CharField(max_length=100, label="Nominee name")
    nominee_relation = forms.CharField(max_length=30, label="Nominee's relation to you")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["start_date"].initial = self.fields["start_date"].initial or timezone.localdate()


class ClaimForm(forms.Form):
    incident_date = forms.DateField(widget=DATE, label="When did it happen?")
    description = forms.CharField(widget=forms.Textarea(attrs={"rows": 3}), label="What happened?")
    provider_name = forms.CharField(max_length=150, label="Garage or hospital")
    claimed_amount = forms.DecimalField(min_value=1, decimal_places=2, label="Estimated cost (₹)")


class UploadForm(forms.Form):
    doc_type = forms.ChoiceField(choices=DocumentType.choices, label="Document")
    file = forms.FileField(help_text="PDF, JPG or PNG, up to 5 MB")


class SurveyForm(forms.Form):
    findings = forms.CharField(widget=forms.Textarea(attrs={"rows": 3}))
    estimated_loss = forms.DecimalField(min_value=0, decimal_places=2, label="Assessed loss (₹)")


class ApproveForm(forms.Form):
    amount = forms.DecimalField(min_value=1, required=False, label="Amount (blank = maximum payable)")


class RejectForm(forms.Form):
    reason = forms.CharField(max_length=255)


class SettleForm(forms.Form):
    payout_reference = forms.CharField(max_length=64, label="Bank payment reference")


class AssignForm(forms.Form):
    surveyor = forms.ModelChoiceField(queryset=None)

    def __init__(self, *args, **kwargs):
        from apps.accounts.models import Role, User

        super().__init__(*args, **kwargs)
        self.fields["surveyor"].queryset = User.objects.filter(role=Role.SURVEYOR, is_active=True)
        self.fields["surveyor"].label_from_instance = lambda user: user.full_name
