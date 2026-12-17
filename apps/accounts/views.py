from django.shortcuts import get_object_or_404
from drf_spectacular.utils import extend_schema
from rest_framework import generics, status
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework_simplejwt.exceptions import TokenError
from rest_framework_simplejwt.tokens import RefreshToken
from rest_framework_simplejwt.views import TokenObtainPairView, TokenRefreshView

from apps.common.exceptions import DomainError, ForbiddenError
from apps.common.permissions import has_role

from . import services
from .models import Role, User
from .serializers import (
    KYCReviewSerializer,
    KYCSerializer,
    LoginSerializer,
    LogoutSerializer,
    RegisterSerializer,
    StaffUserCreateSerializer,
    UserSerializer,
)


class RegisterView(generics.GenericAPIView):
    permission_classes = [AllowAny]
    authentication_classes: list = []
    serializer_class = RegisterSerializer
    throttle_scope = "login"

    @extend_schema(responses={201: UserSerializer})
    def post(self, request):
        data = self.get_serializer(data=request.data)
        data.is_valid(raise_exception=True)
        user = services.register_user(**data.validated_data)
        return Response(UserSerializer(user).data, status=status.HTTP_201_CREATED)


class LoginView(TokenObtainPairView):
    serializer_class = LoginSerializer
    throttle_scope = "login"


class RefreshView(TokenRefreshView):
    throttle_scope = "login"


class LogoutView(generics.GenericAPIView):
    serializer_class = LogoutSerializer

    @extend_schema(responses={204: None})
    def post(self, request):
        data = self.get_serializer(data=request.data)
        data.is_valid(raise_exception=True)
        try:
            token = RefreshToken(data.validated_data["refresh"])
        except TokenError as exc:
            raise DomainError("Refresh token is invalid or expired.", code="invalid_token") from exc
        if str(token.get("user_id")) != str(request.user.pk):
            raise ForbiddenError("This token does not belong to you.")
        token.blacklist()
        return Response(status=status.HTTP_204_NO_CONTENT)


class MeView(generics.RetrieveUpdateAPIView):
    serializer_class = UserSerializer
    http_method_names = ["get", "patch", "options"]

    def get_object(self):
        return self.request.user


class KYCSubmitView(generics.GenericAPIView):
    serializer_class = KYCSerializer

    @extend_schema(responses={200: UserSerializer})
    def post(self, request):
        data = self.get_serializer(data=request.data)
        data.is_valid(raise_exception=True)
        user = services.submit_kyc(request.user, **data.validated_data)
        return Response(UserSerializer(user).data)


class UserListCreateView(generics.ListAPIView):
    permission_classes = [has_role(Role.ADMIN, Role.UNDERWRITER)]
    serializer_class = UserSerializer
    queryset = User.objects.order_by("id")
    filterset_fields = ["role", "kyc_status"]
    ordering_fields = ["id", "date_joined"]

    @extend_schema(request=StaffUserCreateSerializer, responses={201: UserSerializer})
    def post(self, request):
        if not (request.user.is_superuser or request.user.role == Role.ADMIN):
            raise ForbiddenError("Only an admin can create users.")
        data = StaffUserCreateSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        user = services.register_user(**data.validated_data)
        return Response(UserSerializer(user).data, status=status.HTTP_201_CREATED)


class UserDetailView(generics.RetrieveAPIView):
    permission_classes = [has_role(Role.ADMIN, Role.UNDERWRITER)]
    serializer_class = UserSerializer
    queryset = User.objects.all()


class KYCReviewView(generics.GenericAPIView):
    permission_classes = [has_role(Role.ADMIN, Role.UNDERWRITER)]
    serializer_class = KYCReviewSerializer

    @extend_schema(responses={200: UserSerializer})
    def post(self, request, pk):
        data = self.get_serializer(data=request.data)
        data.is_valid(raise_exception=True)
        user = services.review_kyc(get_object_or_404(User, pk=pk), **data.validated_data)
        return Response(UserSerializer(user).data)
