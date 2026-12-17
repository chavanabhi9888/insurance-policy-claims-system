from django.contrib.auth.models import AbstractBaseUser, BaseUserManager, PermissionsMixin
from django.core.validators import RegexValidator
from django.db import models
from django.db.models.functions import Lower
from django.utils import timezone
from simple_history.models import HistoricalRecords


class Role(models.TextChoices):
    CUSTOMER = "CUSTOMER", "Customer"
    AGENT = "AGENT", "Agent / POSP"
    SURVEYOR = "SURVEYOR", "Surveyor"
    CLAIMS_OFFICER = "CLAIMS_OFFICER", "Claims officer"
    UNDERWRITER = "UNDERWRITER", "Underwriter"
    ADMIN = "ADMIN", "Admin"


class KYCStatus(models.TextChoices):
    PENDING = "PENDING", "Not submitted"
    SUBMITTED = "SUBMITTED", "Submitted"
    VERIFIED = "VERIFIED", "Verified"
    REJECTED = "REJECTED", "Rejected"


pan_validator = RegexValidator(r"^[A-Z]{5}[0-9]{4}[A-Z]\Z", "Enter a valid PAN, e.g. ABCDE1234F.")
aadhaar_last4_validator = RegexValidator(r"^[0-9]{4}\Z", "Enter the last 4 digits only.")
pincode_validator = RegexValidator(r"^[1-9][0-9]{5}\Z", "Enter a 6 digit PIN code.")


class UserManager(BaseUserManager):
    use_in_migrations = True

    def create_user(self, email, password=None, **extra):
        if not email:
            raise ValueError("Email is required")
        user = self.model(email=email.strip().lower(), **extra)
        user.set_password(password)
        user.save(using=self._db)
        return user

    def create_superuser(self, email, password=None, **extra):
        extra.update(is_staff=True, is_superuser=True, role=Role.ADMIN)
        return self.create_user(email, password, **extra)

    def get_by_natural_key(self, email):
        return self.get(email__iexact=email)


class User(AbstractBaseUser, PermissionsMixin):
    email = models.EmailField(unique=True)
    full_name = models.CharField(max_length=150)
    phone = models.CharField(max_length=15, blank=True)
    role = models.CharField(max_length=20, choices=Role.choices, default=Role.CUSTOMER, db_index=True)
    is_active = models.BooleanField(default=True)
    is_staff = models.BooleanField(default=False)
    date_joined = models.DateTimeField(default=timezone.now)

    # KYC. The full Aadhaar number is intentionally never stored.
    pan = models.CharField(max_length=10, blank=True, validators=[pan_validator])
    aadhaar_last4 = models.CharField(max_length=4, blank=True, validators=[aadhaar_last4_validator])
    date_of_birth = models.DateField(null=True, blank=True)
    address = models.CharField(max_length=255, blank=True)
    city = models.CharField(max_length=80, blank=True)
    pincode = models.CharField(max_length=6, blank=True, validators=[pincode_validator])
    kyc_status = models.CharField(max_length=10, choices=KYCStatus.choices, default=KYCStatus.PENDING)

    history = HistoricalRecords(excluded_fields=["password", "last_login"])

    objects = UserManager()

    USERNAME_FIELD = "email"
    REQUIRED_FIELDS = ["full_name"]

    class Meta:
        ordering = ["id"]
        constraints = [
            models.UniqueConstraint(Lower("email"), name="user_email_ci_unique"),
            models.UniqueConstraint(fields=["pan"], condition=~models.Q(pan=""), name="user_pan_unique"),
        ]

    def __str__(self):
        return self.email
