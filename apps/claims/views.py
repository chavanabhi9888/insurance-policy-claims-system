from django.http import FileResponse
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import OpenApiTypes, extend_schema
from rest_framework import mixins, status, viewsets
from rest_framework.decorators import action
from rest_framework.parsers import MultiPartParser
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from apps.accounts.models import Role
from apps.common.permissions import has_role
from apps.policies.selectors import policies_for

from . import selectors, services
from .serializers import (
    ApproveSerializer,
    AssignSerializer,
    AuditSerializer,
    ClaimCreateSerializer,
    ClaimSerializer,
    DocumentSerializer,
    DocumentUploadSerializer,
    NoteSerializer,
    RejectSerializer,
    SettleSerializer,
    SurveySerializer,
    TimelineSerializer,
)

OFFICERS = (Role.CLAIMS_OFFICER, Role.ADMIN)
APPROVERS = (Role.CLAIMS_OFFICER, Role.UNDERWRITER, Role.ADMIN)


class ClaimViewSet(mixins.ListModelMixin, mixins.RetrieveModelMixin, viewsets.GenericViewSet):
    """Visibility comes from the queryset (404); the action's role list gives 403."""

    serializer_class = ClaimSerializer
    filterset_fields = {"status": ["exact"], "policy": ["exact"], "sla_breached_at": ["isnull"]}
    ordering_fields = ["reported_at", "sla_due_at", "claimed_amount"]
    role_rules = {
        "create": (Role.CUSTOMER, Role.AGENT, *OFFICERS),
        "request_documents": OFFICERS,
        "assign_surveyor": OFFICERS,
        "verify_document": OFFICERS,
        "survey": (Role.SURVEYOR,),
        "approve": APPROVERS,
        "reject": APPROVERS,
        "settle": OFFICERS,
        "close": OFFICERS,
        "withdraw": (Role.CUSTOMER,),
        "history": APPROVERS,
    }

    def get_queryset(self):
        return selectors.claims_for(self.request.user)

    def get_permissions(self):
        roles = self.role_rules.get(self.action)
        return [has_role(*roles)()] if roles else [IsAuthenticated()]

    def _input(self, serializer_class):
        data = serializer_class(data=self.request.data)
        data.is_valid(raise_exception=True)
        return data.validated_data

    def _claim_response(self, claim, code=status.HTTP_200_OK):
        return Response(ClaimSerializer(claim).data, status=code)

    def _run(self, service, serializer_class=None, **extra):
        values = self._input(serializer_class) if serializer_class else {}
        return self._claim_response(
            service(claim=self.get_object(), actor=self.request.user, **values, **extra)
        )

    @extend_schema(request=ClaimCreateSerializer, responses={201: ClaimSerializer})
    def create(self, request):
        values = dict(self._input(ClaimCreateSerializer))
        policy = get_object_or_404(policies_for(request.user), pk=values.pop("policy_id"))
        claim = services.register_claim(policy=policy, actor=request.user, **values)
        return self._claim_response(claim, status.HTTP_201_CREATED)

    @extend_schema(request=NoteSerializer)
    @action(detail=True, methods=["post"], url_path="request-documents")
    def request_documents(self, request, pk=None):
        return self._run(services.request_documents, NoteSerializer)

    @extend_schema(request=AssignSerializer)
    @action(detail=True, methods=["post"], url_path="assign-surveyor")
    def assign_surveyor(self, request, pk=None):
        return self._run(services.assign_surveyor, AssignSerializer)

    @extend_schema(request=SurveySerializer)
    @action(detail=True, methods=["post"])
    def survey(self, request, pk=None):
        return self._run(services.submit_survey, SurveySerializer)

    @extend_schema(request=ApproveSerializer)
    @action(detail=True, methods=["post"])
    def approve(self, request, pk=None):
        return self._run(services.approve_claim, ApproveSerializer)

    @extend_schema(request=RejectSerializer)
    @action(detail=True, methods=["post"])
    def reject(self, request, pk=None):
        return self._run(services.reject_claim, RejectSerializer)

    @extend_schema(request=SettleSerializer)
    @action(detail=True, methods=["post"])
    def settle(self, request, pk=None):
        return self._run(services.settle_claim, SettleSerializer)

    @extend_schema(request=NoteSerializer)
    @action(detail=True, methods=["post"])
    def close(self, request, pk=None):
        return self._run(services.close_claim, NoteSerializer)

    @extend_schema(request=NoteSerializer)
    @action(detail=True, methods=["post"])
    def withdraw(self, request, pk=None):
        return self._run(services.withdraw_claim, NoteSerializer)

    @extend_schema(methods=["GET"], responses=DocumentSerializer(many=True))
    @extend_schema(methods=["POST"], request=DocumentUploadSerializer, responses={201: DocumentSerializer})
    @action(detail=True, methods=["get", "post"], parser_classes=[MultiPartParser])
    def documents(self, request, pk=None):
        claim = self.get_object()
        if request.method == "GET":
            return Response(DocumentSerializer(claim.documents.all(), many=True).data)
        values = self._input(DocumentUploadSerializer)
        document = services.add_document(
            claim=claim, actor=request.user, doc_type=values["doc_type"], upload=values["file"]
        )
        return Response(DocumentSerializer(document).data, status=status.HTTP_201_CREATED)

    @extend_schema(responses={200: OpenApiTypes.BINARY})
    @action(detail=True, methods=["get"], url_path=r"documents/(?P<document_id>\d+)/download")
    def download_document(self, request, pk=None, document_id=None):
        document = get_object_or_404(self.get_object().documents, pk=document_id)
        return FileResponse(document.file.open("rb"), as_attachment=True, filename=document.original_name)

    @extend_schema(request=None, responses=DocumentSerializer)
    @action(detail=True, methods=["post"], url_path=r"documents/(?P<document_id>\d+)/verify")
    def verify_document(self, request, pk=None, document_id=None):
        document = get_object_or_404(self.get_object().documents, pk=document_id)
        return Response(
            DocumentSerializer(services.verify_document(document=document, actor=request.user)).data
        )

    @extend_schema(responses=TimelineSerializer(many=True))
    @action(detail=True, methods=["get"])
    def timeline(self, request, pk=None):
        events = self.get_object().events.select_related("actor")
        return Response(TimelineSerializer(events, many=True).data)

    @extend_schema(responses=AuditSerializer(many=True))
    @action(detail=True, methods=["get"])
    def history(self, request, pk=None):
        return Response(AuditSerializer(selectors.audit_trail(self.get_object()), many=True).data)
