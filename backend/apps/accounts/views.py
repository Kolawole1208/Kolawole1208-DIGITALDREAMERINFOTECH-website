from django.contrib.auth import authenticate, login, logout, update_session_auth_hash
from django.db import IntegrityError, transaction
from django.middleware.csrf import get_token
from django.shortcuts import get_object_or_404
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import csrf_protect, ensure_csrf_cookie
from rest_framework import generics, permissions, serializers, status
from rest_framework.exceptions import PermissionDenied
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from apps.training.models import Enrolment, TrainingProgramme
from apps.training.serializers import EnrolmentSerializer as TrainingEnrolmentSerializer
from apps.training.serializers import TrainingProgrammeSerializer

from .models import (
    CustomerProfile,
    QuotationRequest,
    SIWESApplication,
    SIWESPlacement,
    SIWESProgressUpdate,
    StudentProfile,
    User,
)
from .serializers import (
    CustomerProfileSerializer,
    PasswordChangeSerializer,
    QuotationRequestSerializer,
    QuotationStatusSerializer,
    SIWESApplicationSerializer,
    SIWESApplicationUpdateSerializer,
    SIWESApplicationStatusSerializer,
    SIWESPlacementAdminSerializer,
    SIWESPlacementReadSerializer,
    SIWESProgressUpdateSerializer,
    StudentProfileSerializer,
    UserProfileSerializer,
    UserRegistrationSerializer,
    UserSummarySerializer,
)
from .permissions import (
    HasRequiredRole,
    IsPlatformAdministrator,
    is_platform_administrator,
)
from .services import transition_siwes_application


class CSRFTokenView(APIView):
    permission_classes = [permissions.AllowAny]
    authentication_classes = []

    @method_decorator(ensure_csrf_cookie)
    def get(self, request):
        return Response({"csrfToken": get_token(request)})


class RegisterView(generics.CreateAPIView):
    serializer_class = UserRegistrationSerializer
    permission_classes = [permissions.AllowAny]
    authentication_classes = []
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "account_register"

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            user = serializer.save()
        except IntegrityError:
            errors = {}
            if User.objects.filter(
                username__iexact=serializer.validated_data["username"]
            ).exists():
                errors["username"] = [
                    "An account with this username already exists."
                ]
            if User.objects.filter(
                email__iexact=serializer.validated_data["email"]
            ).exists():
                errors["email"] = [
                    "An account with this email already exists."
                ]
            if not errors:
                raise
            return Response(errors, status=status.HTTP_400_BAD_REQUEST)
        return Response(
            {
                "message": "Your account has been created. You can now sign in.",
                "user": UserSummarySerializer(user).data,
            },
            status=status.HTTP_201_CREATED,
        )


@method_decorator(csrf_protect, name="dispatch")
class LoginView(APIView):
    permission_classes = [permissions.AllowAny]
    authentication_classes = []
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "account_login"

    def post(self, request):
        email = request.data.get("email")
        username = request.data.get("username", "")
        password = request.data.get("password", "")
        identifier = email if email is not None else username
        if not isinstance(identifier, str) or not isinstance(password, str):
            return Response(
                {"detail": "Invalid credentials."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        identifier = identifier.strip()
        if email is not None:
            username = User.objects.filter(email__iexact=identifier).values_list(
                "username",
                flat=True,
            ).first()
        else:
            username = identifier

        user = (
            authenticate(
                request=request._request,
                username=username,
                password=password,
            )
            if username
            else None
        )
        if user is None:
            return Response(
                {"detail": "Invalid email or password."},
                status=status.HTTP_401_UNAUTHORIZED,
            )

        login(request._request, user)
        return Response(
            {
                "user": UserSummarySerializer(user).data,
                "csrfToken": get_token(request._request),
            }
        )


class LogoutView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request):
        logout(request._request)
        return Response({"message": "You have been signed out."})


class CurrentAccountView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        return Response(UserSummarySerializer(request.user).data)

    def patch(self, request):
        editable_fields = {"email", "first_name", "last_name"}
        unsupported_fields = set(request.data.keys()) - editable_fields
        if unsupported_fields:
            raise serializers.ValidationError(
                {
                    "fields": (
                        "Unsupported profile fields: "
                        + ", ".join(sorted(unsupported_fields))
                    )
                }
            )

        serializer = UserProfileSerializer(
            request.user,
            data=request.data,
            partial=True,
        )
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(UserSummarySerializer(request.user).data)


class ChangePasswordView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request):
        serializer = PasswordChangeSerializer(
            data=request.data,
            context={"request": request},
        )
        serializer.is_valid(raise_exception=True)
        request.user.set_password(serializer.validated_data["new_password"])
        request.user.save(update_fields=["password"])
        update_session_auth_hash(request._request, request.user)
        return Response({"message": "Your password has been changed."})


class PortalProfileView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        user = request.user
        profile_data = None
        if user.role == User.Role.CUSTOMER:
            profile = CustomerProfile.objects.filter(user=user).first()
            if profile:
                profile_data = CustomerProfileSerializer(profile).data
        elif user.role == User.Role.STUDENT:
            profile = StudentProfile.objects.filter(user=user).first()
            if profile:
                profile_data = StudentProfileSerializer(profile).data

        return Response(
            {
                "user": UserSummarySerializer(user).data,
                "profile": profile_data,
            }
        )

    @transaction.atomic
    def patch(self, request):
        user = request.user
        user_fields = {"email", "first_name", "last_name"}
        if user.role == User.Role.CUSTOMER:
            profile_model = CustomerProfile
            profile_serializer_class = CustomerProfileSerializer
        elif user.role == User.Role.STUDENT:
            profile_model = StudentProfile
            profile_serializer_class = StudentProfileSerializer
        else:
            profile_model = None
            profile_serializer_class = None

        profile_fields = (
            set(profile_serializer_class().fields)
            if profile_serializer_class
            else set()
        )
        supplied_fields = set(request.data.keys())
        unknown_fields = supplied_fields - user_fields - profile_fields
        if unknown_fields:
            raise serializers.ValidationError(
                {"fields": f"Unsupported profile fields: {', '.join(sorted(unknown_fields))}"}
            )

        user_serializer = UserProfileSerializer(
            user,
            data={key: request.data[key] for key in user_fields & supplied_fields},
            partial=True,
        )
        user_serializer.is_valid(raise_exception=True)

        profile_serializer = None
        if profile_fields & supplied_fields:
            profile = profile_model.objects.filter(user=user).first()
            if profile is None:
                profile = profile_model(user=user)
            profile_serializer = profile_serializer_class(
                profile,
                data={key: request.data[key] for key in profile_fields & supplied_fields},
                partial=True,
            )
            profile_serializer.is_valid(raise_exception=True)

        user_serializer.save()
        if profile_serializer:
            profile_serializer.save()

        return Response(self._serialize_profile(user))

    @staticmethod
    def _serialize_profile(user):
        profile_data = None
        if user.role == User.Role.CUSTOMER:
            profile = CustomerProfile.objects.filter(user=user).first()
            if profile:
                profile_data = CustomerProfileSerializer(profile).data
        elif user.role == User.Role.STUDENT:
            profile = StudentProfile.objects.filter(user=user).first()
            if profile:
                profile_data = StudentProfileSerializer(profile).data
        return {"user": UserSummarySerializer(user).data, "profile": profile_data}


class CustomerPortalProfileView(PortalProfileView):
    permission_classes = [HasRequiredRole]
    required_roles = [User.Role.CUSTOMER]


class StudentPortalProfileView(PortalProfileView):
    permission_classes = [HasRequiredRole]
    required_roles = [User.Role.STUDENT]


class CustomerDashboardView(APIView):
    permission_classes = [HasRequiredRole]
    required_roles = [User.Role.CUSTOMER]

    def get(self, request):
        requests = QuotationRequest.objects.filter(customer=request.user)
        open_statuses = (
            QuotationRequest.Status.NEW,
            QuotationRequest.Status.REVIEWING,
        )
        quoted_statuses = (
            QuotationRequest.Status.QUOTED,
            QuotationRequest.Status.ACCEPTED,
            QuotationRequest.Status.DECLINED,
        )
        profile = CustomerProfile.objects.filter(user=request.user).first()
        return Response(
            {
                "user": UserSummarySerializer(request.user).data,
                "accountStatus": "active" if request.user.is_active else "inactive",
                "profile": (
                    CustomerProfileSerializer(profile).data
                    if profile
                    else None
                ),
                "summary": {
                    "enquiries": requests.count(),
                    "awaitingReview": requests.filter(status__in=open_statuses).count(),
                    "quotationStatusUpdated": requests.filter(
                        status__in=quoted_statuses
                    ).count(),
                },
                "recentActivity": QuotationRequestSerializer(
                    requests[:5],
                    many=True,
                ).data,
            }
        )


class StudentDashboardView(APIView):
    permission_classes = [HasRequiredRole]
    required_roles = [User.Role.STUDENT]

    def get(self, request):
        applications = SIWESApplication.objects.filter(student=request.user)
        profile = StudentProfile.objects.filter(user=request.user).first()
        available_programmes = TrainingProgramme.objects.filter(
            is_active=True,
            is_published=True,
            archived_at__isnull=True,
        )
        enrolments = Enrolment.objects.filter(student=request.user).select_related(
            "course__programme"
        )
        return Response(
            {
                "user": UserSummarySerializer(request.user).data,
                "accountStatus": "active" if request.user.is_active else "inactive",
                "profile": (
                    StudentProfileSerializer(profile).data
                    if profile
                    else None
                ),
                "siwes": {
                    "totalApplications": applications.count(),
                    "recentApplications": SIWESApplicationSerializer(
                        applications[:5],
                        many=True,
                    ).data,
                },
                "training": {
                    "availablePrograms": TrainingProgrammeSerializer(
                        available_programmes[:5],
                        many=True,
                    ).data,
                    "enrollments": TrainingEnrolmentSerializer(
                        enrolments[:5],
                        many=True,
                    ).data,
                    "message": (
                        "Training information is available."
                        if available_programmes.exists() or enrolments.exists()
                        else "No course or enrolment information is available yet."
                    ),
                },
                "certificationPreparation": {
                    "progressAvailable": False,
                    "practiceExams": [],
                    "message": (
                        "Certification preparation progress is not available yet."
                    ),
                },
            }
        )


class StudentTrainingView(APIView):
    permission_classes = [HasRequiredRole]
    required_roles = [User.Role.STUDENT]

    def get(self, request):
        return Response(
            {
                "availablePrograms": [],
                "enrollments": [],
                "message": "No course or enrolment information is available yet.",
            }
        )


class StudentCertificationPreparationView(APIView):
    permission_classes = [HasRequiredRole]
    required_roles = [User.Role.STUDENT]

    def get(self, request):
        return Response(
            {
                "progressAvailable": False,
                "practiceExams": [],
                "message": (
                    "Certification preparation progress is not available yet."
                ),
            }
        )


class QuotationRequestListCreateView(generics.ListCreateAPIView):
    serializer_class = QuotationRequestSerializer
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "quotation_requests"

    def get_permissions(self):
        if self.request.method == "POST":
            return [permissions.AllowAny()]
        return [permissions.IsAuthenticated()]

    def get_queryset(self):
        queryset = QuotationRequest.objects.select_related("customer")
        if IsPlatformAdministrator().has_permission(self.request, self):
            return queryset
        return queryset.filter(customer=self.request.user)

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        quotation = serializer.save()
        return Response(
            {
                "message": "Your quotation request was received.",
                "reference": quotation.reference,
                "quotation": self.get_serializer(quotation).data,
            },
            status=status.HTTP_201_CREATED,
        )


class CustomerEnquiryListCreateView(QuotationRequestListCreateView):
    permission_classes = [HasRequiredRole]
    required_roles = [User.Role.CUSTOMER]

    def get_permissions(self):
        return [HasRequiredRole()]

    def get_queryset(self):
        return QuotationRequest.objects.filter(
            customer=self.request.user
        ).select_related("customer")


class CustomerQuotationListView(generics.ListAPIView):
    serializer_class = QuotationRequestSerializer
    permission_classes = [HasRequiredRole]
    required_roles = [User.Role.CUSTOMER]

    def get_queryset(self):
        return QuotationRequest.objects.filter(
            customer=self.request.user,
            status__in=(
                QuotationRequest.Status.QUOTED,
                QuotationRequest.Status.ACCEPTED,
                QuotationRequest.Status.DECLINED,
            ),
        )


class QuotationRequestDetailView(generics.RetrieveAPIView):
    serializer_class = QuotationRequestSerializer
    permission_classes = [permissions.IsAuthenticated]
    lookup_field = "reference"

    def get_queryset(self):
        queryset = QuotationRequest.objects.select_related("customer")
        if IsPlatformAdministrator().has_permission(self.request, self):
            return queryset
        return queryset.filter(customer=self.request.user)


class QuotationRequestStatusView(generics.UpdateAPIView):
    serializer_class = QuotationStatusSerializer
    permission_classes = [IsPlatformAdministrator]
    http_method_names = ["patch", "options"]
    lookup_field = "reference"

    def get_queryset(self):
        return QuotationRequest.objects.all()


class SIWESApplicationListCreateView(generics.ListCreateAPIView):
    serializer_class = SIWESApplicationSerializer
    required_roles = [User.Role.STUDENT]

    def get_permissions(self):
        if self.request.method == "POST":
            return [HasRequiredRole()]
        return [permissions.IsAuthenticated()]

    def get_queryset(self):
        queryset = SIWESApplication.objects.select_related(
            "student",
            "reviewed_by",
            "placement__supervisor",
        ).prefetch_related("placement__progress_updates")
        if IsPlatformAdministrator().has_permission(self.request, self):
            return queryset
        if self.request.user.role == User.Role.STUDENT:
            return queryset.filter(student=self.request.user)
        if self.request.user.role in {User.Role.INSTRUCTOR, User.Role.STAFF}:
            return queryset.filter(placement__supervisor=self.request.user)
        raise PermissionDenied(
            "Only students, assigned supervisors, and authorised administrators can view applications."
        )

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        application = serializer.save()
        return Response(
            {
                "message": "Your SIWES application was received for review.",
                "application": self.get_serializer(application).data,
            },
            status=status.HTTP_201_CREATED,
        )


class SIWESApplicationStatusView(generics.UpdateAPIView):
    serializer_class = SIWESApplicationStatusSerializer
    permission_classes = [IsPlatformAdministrator]
    http_method_names = ["patch", "options"]
    lookup_field = "reference"

    def get_queryset(self):
        return SIWESApplication.objects.all()

    def update(self, request, *args, **kwargs):
        application = self.get_object()
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        application = transition_siwes_application(
            application.pk,
            request.user,
            serializer.validated_data["status"],
            serializer.validated_data.get("information_requested", ""),
        )
        return Response(
            SIWESApplicationSerializer(
                application,
                context={"request": request},
            ).data
        )


class SIWESApplicationApplicantUpdateView(generics.UpdateAPIView):
    serializer_class = SIWESApplicationUpdateSerializer
    permission_classes = [HasRequiredRole]
    required_roles = [User.Role.STUDENT]
    http_method_names = ["patch", "options"]
    lookup_field = "reference"

    def get_queryset(self):
        return SIWESApplication.objects.filter(student=self.request.user)

    def update(self, request, *args, **kwargs):
        partial = kwargs.pop("partial", False)
        application = self.get_object()
        serializer = self.get_serializer(
            application,
            data=request.data,
            partial=partial,
        )
        serializer.is_valid(raise_exception=True)
        application = serializer.save()
        return Response(
            SIWESApplicationSerializer(
                application,
                context={"request": request},
            ).data
        )


def siwes_placements_for_user(user):
    queryset = SIWESPlacement.objects.select_related(
        "application__student",
        "supervisor",
    ).prefetch_related("progress_updates__created_by")
    if is_platform_administrator(user):
        return queryset
    if user.role == User.Role.STUDENT:
        return queryset.filter(application__student=user)
    if user.role in {User.Role.INSTRUCTOR, User.Role.STAFF}:
        return queryset.filter(supervisor=user)
    raise PermissionDenied("Your account cannot access SIWES placements.")


class SIWESPlacementListCreateView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        placements = siwes_placements_for_user(request.user)
        return Response(
            SIWESPlacementReadSerializer(
                placements,
                many=True,
                context={"request": request},
            ).data
        )

    def post(self, request):
        if not IsPlatformAdministrator().has_permission(request, self):
            raise PermissionDenied("Only an authorised administrator can assign SIWES placements.")
        serializer = SIWESPlacementAdminSerializer(
            data=request.data,
            context={"request": request},
        )
        serializer.is_valid(raise_exception=True)
        placement = serializer.save()
        return Response(
            SIWESPlacementAdminSerializer(placement).data,
            status=status.HTTP_201_CREATED,
        )


class SIWESPlacementDetailView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request, pk):
        placement = get_object_or_404(siwes_placements_for_user(request.user), pk=pk)
        return Response(
            SIWESPlacementReadSerializer(
                placement,
                context={"request": request},
            ).data
        )

    def patch(self, request, pk):
        if not IsPlatformAdministrator().has_permission(request, self):
            raise PermissionDenied("Only an authorised administrator can update SIWES placements.")
        placement = get_object_or_404(SIWESPlacement, pk=pk)
        serializer = SIWESPlacementAdminSerializer(
            placement,
            data=request.data,
            partial=True,
            context={"request": request},
        )
        serializer.is_valid(raise_exception=True)
        placement = serializer.save()
        return Response(SIWESPlacementAdminSerializer(placement).data)


class SIWESPlacementProgressView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request, pk):
        placement = get_object_or_404(siwes_placements_for_user(request.user), pk=pk)
        updates = placement.progress_updates.select_related("created_by")
        if request.user.role == User.Role.STUDENT:
            updates = updates.filter(visible_to_student=True)
        return Response(SIWESProgressUpdateSerializer(updates, many=True).data)

    def post(self, request, pk):
        placement = get_object_or_404(
            SIWESPlacement.objects.select_related("application", "supervisor"),
            pk=pk,
        )
        is_admin = IsPlatformAdministrator().has_permission(request, self)
        is_assigned_supervisor = (
            request.user.is_active
            and request.user.role in {User.Role.INSTRUCTOR, User.Role.STAFF}
            and placement.supervisor_id == request.user.pk
        )
        if not (is_admin or is_assigned_supervisor):
            raise PermissionDenied("Only the assigned supervisor or an administrator can record SIWES progress.")
        if placement.application.status != SIWESApplication.Status.IN_PROGRESS:
            raise PermissionDenied("Progress updates are available only for in-progress placements.")
        serializer = SIWESProgressUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        update = serializer.save(
            placement=placement,
            created_by=request.user,
            visible_to_student=True,
        )
        return Response(
            SIWESProgressUpdateSerializer(update).data,
            status=status.HTTP_201_CREATED,
        )
