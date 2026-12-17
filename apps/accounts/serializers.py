from rest_framework import serializers
from rest_framework_simplejwt.serializers import TokenObtainPairSerializer

from .models import Role, User, aadhaar_last4_validator, pincode_validator


class UserSerializer(serializers.ModelSerializer):
    pan_masked = serializers.SerializerMethodField()

    class Meta:
        model = User
        fields = ["id", "email", "full_name", "phone", "role", "kyc_status", "pan_masked", "city", "pincode"]
        read_only_fields = ["id", "email", "role", "kyc_status", "pan_masked"]

    def get_pan_masked(self, user) -> str:
        return f"XXXXXX{user.pan[-4:]}" if user.pan else ""


class RegisterSerializer(serializers.Serializer):
    email = serializers.EmailField()
    password = serializers.CharField(write_only=True, max_length=128, style={"input_type": "password"})
    full_name = serializers.CharField(max_length=150)
    phone = serializers.CharField(max_length=15, required=False, default="")


class StaffUserCreateSerializer(RegisterSerializer):
    role = serializers.ChoiceField(choices=Role.choices)


class KYCSerializer(serializers.Serializer):
    pan = serializers.RegexField(r"^[A-Za-z]{5}[0-9]{4}[A-Za-z]$")
    aadhaar_last4 = serializers.CharField(validators=[aadhaar_last4_validator])
    date_of_birth = serializers.DateField()
    address = serializers.CharField(max_length=255)
    city = serializers.CharField(max_length=80)
    pincode = serializers.CharField(validators=[pincode_validator])


class KYCReviewSerializer(serializers.Serializer):
    approve = serializers.BooleanField()


class LogoutSerializer(serializers.Serializer):
    refresh = serializers.CharField()


class LoginSerializer(TokenObtainPairSerializer):
    @classmethod
    def get_token(cls, user):
        token = super().get_token(user)
        token["role"] = user.role
        return token
