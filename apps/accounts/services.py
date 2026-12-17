from django.contrib.auth.password_validation import validate_password
from django.db import transaction

from apps.common.exceptions import ConflictError, DomainError

from .models import KYCStatus, Role, User


@transaction.atomic
def register_user(*, email: str, password: str, full_name: str, phone: str = "", role=Role.CUSTOMER) -> User:
    email = email.strip().lower()
    if User.objects.filter(email__iexact=email).exists():
        raise ConflictError("An account with this email already exists.", code="email_taken")
    validate_password(password, User(email=email, full_name=full_name))
    return User.objects.create_user(
        email, password, full_name=full_name, phone=phone, role=role, is_staff=role == Role.ADMIN
    )


@transaction.atomic
def submit_kyc(user: User, *, pan: str, aadhaar_last4: str, date_of_birth, address, city, pincode) -> User:
    user = User.objects.select_for_update().get(pk=user.pk)
    if user.kyc_status == KYCStatus.VERIFIED:
        raise ConflictError("KYC is already verified.", code="kyc_already_verified")
    pan = pan.upper()
    if User.objects.exclude(pk=user.pk).filter(pan=pan).exists():
        raise ConflictError("This PAN is linked to another account.", code="pan_taken")
    user.pan, user.aadhaar_last4, user.date_of_birth = pan, aadhaar_last4, date_of_birth
    user.address, user.city, user.pincode = address, city, pincode
    user.kyc_status = KYCStatus.SUBMITTED
    user.full_clean(exclude=["password"], validate_unique=False, validate_constraints=False)
    user.save()
    return user


@transaction.atomic
def review_kyc(user: User, *, approve: bool) -> User:
    user = User.objects.select_for_update().get(pk=user.pk)
    if user.kyc_status != KYCStatus.SUBMITTED:
        raise DomainError("Only submitted KYC can be reviewed.", code="kyc_not_submitted")
    user.kyc_status = KYCStatus.VERIFIED if approve else KYCStatus.REJECTED
    user.save(update_fields=["kyc_status"])
    return user
