from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.db import IntegrityError, transaction
from django.test import TestCase
from rest_framework.test import APIClient

from .models import (
    CustomerProfile,
    QuotationRequest,
    SIWESApplication,
    SIWESPlacement,
    SIWESProgressUpdate,
    StudentProfile,
)

User = get_user_model()


class APIBaseTestCase(TestCase):
    def setUp(self):
        cache.clear()
        self.client = APIClient()

    def create_user(self, username, role, *, is_staff=False, is_superuser=False):
        user = User.objects.create_user(
            username=username,
            email=f"{username}@example.com",
            password="Secure-Test-Password-908!",
            first_name=username.title(),
            last_name="Tester",
            role=role,
            is_staff=is_staff,
            is_superuser=is_superuser,
        )
        if role == User.Role.STUDENT:
            StudentProfile.objects.create(user=user)
        elif role == User.Role.CUSTOMER:
            CustomerProfile.objects.create(user=user)
        return user


class AccountAPITests(APIBaseTestCase):
    def test_registration_creates_customer_with_hashed_password(self):
        response = self.client.post(
            "/api/v1/accounts/register/",
            {
                "username": "newcustomer",
                "email": "customer@example.com",
                "password": "Secure-Unique-Password-908!",
                "first_name": "New",
                "last_name": "Customer",
                "role": User.Role.CUSTOMER,
            },
            format="json",
        )

        self.assertEqual(response.status_code, 201)
        user = User.objects.get(username="newcustomer")
        self.assertTrue(user.check_password("Secure-Unique-Password-908!"))
        self.assertNotEqual(user.password, "Secure-Unique-Password-908!")
        self.assertTrue(CustomerProfile.objects.filter(user=user).exists())

    def test_registration_creates_student_profile_and_email_is_unique(self):
        response = self.client.post(
            "/api/v1/accounts/register/",
            {
                "username": "newstudent",
                "email": "student@example.com",
                "password": "Secure-Unique-Password-908!",
                "first_name": "New",
                "last_name": "Student",
                "role": User.Role.STUDENT,
            },
            format="json",
        )
        self.assertEqual(response.status_code, 201)
        student = User.objects.get(username="newstudent")
        self.assertTrue(StudentProfile.objects.filter(user=student).exists())

        duplicate_email = self.client.post(
            "/api/v1/accounts/register/",
            {
                "username": "anotherstudent",
                "email": "STUDENT@example.com",
                "password": "Secure-Unique-Password-908!",
                "first_name": "Another",
                "last_name": "Student",
                "role": User.Role.STUDENT,
            },
            format="json",
        )
        self.assertEqual(duplicate_email.status_code, 400)
        self.assertFalse(User.objects.filter(username="anotherstudent").exists())

    def test_registration_cannot_create_privileged_roles(self):
        response = self.client.post(
            "/api/v1/accounts/register/",
            {
                "username": "attemptadmin",
                "email": "attemptadmin@example.com",
                "password": "Secure-Unique-Password-908!",
                "first_name": "Attempt",
                "last_name": "Admin",
                "role": User.Role.ADMINISTRATOR,
            },
            format="json",
        )

        self.assertEqual(response.status_code, 400)
        self.assertFalse(User.objects.filter(username="attemptadmin").exists())

    def test_login_requires_csrf_and_sets_a_session(self):
        user = self.create_user("loginuser", User.Role.CUSTOMER)
        client = APIClient(enforce_csrf_checks=True)
        csrf_response = client.get("/api/v1/accounts/csrf/")
        csrf_token = csrf_response.cookies["csrftoken"].value
        payload = {"username": user.username, "password": "Secure-Test-Password-908!"}

        rejected = client.post("/api/v1/accounts/login/", payload, format="json")
        self.assertEqual(rejected.status_code, 403)

        accepted = client.post(
            "/api/v1/accounts/login/",
            payload,
            format="json",
            HTTP_X_CSRFTOKEN=csrf_token,
        )
        self.assertEqual(accepted.status_code, 200)
        self.assertIn("sessionid", client.cookies)

    def test_current_account_requires_authentication_and_exposes_only_summary(self):
        anonymous_response = self.client.get("/api/v1/accounts/me/")
        self.assertEqual(anonymous_response.status_code, 403)

        user = self.create_user("summaryuser", User.Role.STUDENT)
        self.client.force_authenticate(user)
        response = self.client.get("/api/v1/accounts/me/")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["role"], User.Role.STUDENT)
        self.assertNotIn("password", response.data)

    def test_superuser_manager_assigns_administrator_role(self):
        administrator = User.objects.create_superuser(
            username="platformadmin",
            email="admin@example.com",
            password="Secure-Test-Password-908!",
            first_name="Platform",
            last_name="Admin",
        )

        self.assertEqual(administrator.role, User.Role.ADMINISTRATOR)
        self.assertTrue(administrator.is_staff)
        self.assertTrue(administrator.is_superuser)


class AccountAuthEndpointTests(APIBaseTestCase):
    def registration_payload(self, **overrides):
        return {
            "username": "api-customer",
            "email": "api-customer@example.com",
            "password": "Secure-Unique-Password-908!",
            "first_name": "API",
            "last_name": "Customer",
            **overrides,
        }

    def test_auth_registration_defaults_to_customer_and_normalizes_email(self):
        response = self.client.post(
            "/api/v1/auth/register/",
            self.registration_payload(email="Api-Customer@Example.com"),
            format="json",
        )

        self.assertEqual(response.status_code, 201)
        user = User.objects.get(username="api-customer")
        self.assertEqual(user.role, User.Role.CUSTOMER)
        self.assertEqual(user.email, "api-customer@example.com")
        self.assertNotIn("password", response.data["user"])
        self.assertTrue(CustomerProfile.objects.filter(user=user).exists())

        duplicate = self.client.post(
            "/api/v1/auth/register/",
            self.registration_payload(
                username="another-customer",
                email="API-CUSTOMER@example.com",
            ),
            format="json",
        )
        self.assertEqual(duplicate.status_code, 400)
        self.assertFalse(User.objects.filter(username="another-customer").exists())

    def test_auth_registration_rejects_weak_and_privileged_accounts(self):
        weak_password = self.client.post(
            "/api/v1/auth/register/",
            self.registration_payload(password="password"),
            format="json",
        )
        self.assertEqual(weak_password.status_code, 400)

        privileged_role = self.client.post(
            "/api/v1/auth/register/",
            self.registration_payload(
                username="public-admin",
                email="public-admin@example.com",
                role=User.Role.ADMINISTRATOR,
            ),
            format="json",
        )
        self.assertEqual(privileged_role.status_code, 400)
        self.assertFalse(User.objects.filter(username="public-admin").exists())

    def test_database_enforces_case_insensitive_email_uniqueness(self):
        user = self.create_user("unique-email", User.Role.CUSTOMER)

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                User.objects.create_user(
                    username="duplicate-email",
                    email=user.email.upper(),
                    password="Another-Secure-Password-719!",
                )

    def test_email_login_requires_csrf_and_accepts_email_case_insensitively(self):
        user = self.create_user("email-login", User.Role.CUSTOMER)
        client = APIClient(enforce_csrf_checks=True)
        csrf = client.get("/api/v1/auth/csrf/").cookies["csrftoken"].value
        payload = {
            "email": user.email.upper(),
            "password": "Secure-Test-Password-908!",
        }

        rejected = client.post("/api/v1/auth/login/", payload, format="json")
        self.assertEqual(rejected.status_code, 403)

        accepted = client.post(
            "/api/v1/auth/login/",
            payload,
            format="json",
            HTTP_X_CSRFTOKEN=csrf,
        )
        self.assertEqual(accepted.status_code, 200)
        self.assertEqual(accepted.data["user"]["id"], user.id)
        self.assertIn("sessionid", client.cookies)

    def test_failed_and_inactive_login_share_a_generic_response(self):
        user = self.create_user("inactive-login", User.Role.CUSTOMER)
        invalid = self.client.post(
            "/api/v1/auth/login/",
            {"email": "missing@example.com", "password": "wrong"},
            format="json",
        )
        wrong_password = self.client.post(
            "/api/v1/auth/login/",
            {"email": user.email, "password": "wrong"},
            format="json",
        )
        user.is_active = False
        user.save(update_fields=["is_active"])
        inactive = self.client.post(
            "/api/v1/auth/login/",
            {
                "email": user.email,
                "password": "Secure-Test-Password-908!",
            },
            format="json",
        )

        self.assertEqual(invalid.status_code, 401)
        self.assertEqual(invalid.status_code, wrong_password.status_code)
        self.assertEqual(invalid.status_code, inactive.status_code)
        self.assertEqual(invalid.data, wrong_password.data)
        self.assertEqual(invalid.data, inactive.data)

    def test_current_user_can_patch_only_permitted_profile_fields(self):
        user = self.create_user("profile-owner", User.Role.CUSTOMER)
        self.client.force_authenticate(user)

        updated = self.client.patch(
            "/api/v1/auth/me/",
            {"first_name": "Updated", "email": "updated@example.com"},
            format="json",
        )
        self.assertEqual(updated.status_code, 200)
        self.assertEqual(updated.data["first_name"], "Updated")
        self.assertEqual(updated.data["email"], "updated@example.com")

        role_change = self.client.patch(
            "/api/v1/auth/me/",
            {"role": User.Role.ADMINISTRATOR},
            format="json",
        )
        self.assertEqual(role_change.status_code, 400)
        user.refresh_from_db()
        self.assertEqual(user.role, User.Role.CUSTOMER)

    def test_password_change_validates_current_password_and_keeps_session(self):
        user = self.create_user("password-owner", User.Role.CUSTOMER)
        client = APIClient(enforce_csrf_checks=True)
        csrf = client.get("/api/v1/auth/csrf/").cookies["csrftoken"].value
        login = client.post(
            "/api/v1/auth/login/",
            {
                "email": user.email,
                "password": "Secure-Test-Password-908!",
            },
            format="json",
            HTTP_X_CSRFTOKEN=csrf,
        )
        self.assertEqual(login.status_code, 200)
        csrf = login.data["csrfToken"]

        changed = client.post(
            "/api/v1/auth/change-password/",
            {
                "current_password": "Secure-Test-Password-908!",
                "new_password": "Another-Secure-Password-719!",
                "confirm_new_password": "Another-Secure-Password-719!",
            },
            format="json",
            HTTP_X_CSRFTOKEN=csrf,
        )
        self.assertEqual(changed.status_code, 200)
        self.assertEqual(client.get("/api/v1/auth/me/").status_code, 200)
        user.refresh_from_db()
        self.assertTrue(user.check_password("Another-Secure-Password-719!"))
        self.assertFalse(user.check_password("Secure-Test-Password-908!"))

        wrong_current_password = client.post(
            "/api/v1/auth/change-password/",
            {
                "current_password": "wrong",
                "new_password": "Third-Secure-Password-819!",
                "confirm_new_password": "Third-Secure-Password-819!",
            },
            format="json",
            HTTP_X_CSRFTOKEN=csrf,
        )
        self.assertEqual(wrong_current_password.status_code, 400)

        logged_out = client.post(
            "/api/v1/auth/logout/",
            {},
            format="json",
            HTTP_X_CSRFTOKEN=csrf,
        )
        self.assertEqual(logged_out.status_code, 200)
        self.assertEqual(client.get("/api/v1/auth/me/").status_code, 403)


class PortalAPITests(APIBaseTestCase):
    def test_customer_can_update_only_own_profile(self):
        customer = self.create_user("portalcustomer", User.Role.CUSTOMER)
        self.client.force_authenticate(customer)

        response = self.client.patch(
            "/api/v1/portal/profile/",
            {"phone": "09000000000", "organization": "Local Business"},
            format="json",
        )

        self.assertEqual(response.status_code, 200)
        profile = CustomerProfile.objects.get(user=customer)
        self.assertEqual(profile.phone, "09000000000")
        self.assertEqual(profile.organization, "Local Business")

    def test_student_can_update_profile_and_submit_siwes_application(self):
        student = self.create_user("portalstudent", User.Role.STUDENT)
        self.client.force_authenticate(student)
        profile_response = self.client.patch(
            "/api/v1/portal/profile/",
            {
                "phone": "09011111111",
                "institution": "Example University",
                "department": "Computing",
                "course_of_study": "Computer Science",
            },
            format="json",
        )
        self.assertEqual(profile_response.status_code, 200)
        self.assertEqual(
            StudentProfile.objects.get(user=student).institution,
            "Example University",
        )

        application_response = self.client.post(
            "/api/v1/portal/siwes-applications/",
            {
                "institution": "Example University",
                "department": "Computing",
                "course_of_study": "Computer Science",
                "duration_months": 6,
                "start_date": "2027-01-01",
                "end_date": "2027-06-30",
                "training_interests": "Cloud and software development",
            },
            format="json",
        )
        self.assertEqual(application_response.status_code, 201)
        self.assertEqual(SIWESApplication.objects.count(), 1)

    def test_customer_cannot_submit_siwes_application(self):
        customer = self.create_user("notstudent", User.Role.CUSTOMER)
        self.client.force_authenticate(customer)

        response = self.client.post(
            "/api/v1/portal/siwes-applications/",
            {
                "institution": "Example University",
                "department": "Computing",
                "course_of_study": "Computer Science",
                "duration_months": 6,
                "start_date": "2027-01-01",
                "end_date": "2027-06-30",
                "training_interests": "Cloud",
            },
            format="json",
        )

        self.assertEqual(response.status_code, 403)
        self.assertEqual(SIWESApplication.objects.count(), 0)

    def test_siwes_application_rejects_invalid_date_range(self):
        student = self.create_user("datedstudent", User.Role.STUDENT)
        self.client.force_authenticate(student)

        response = self.client.post(
            "/api/v1/portal/siwes-applications/",
            {
                "institution": "Example University",
                "department": "Computing",
                "course_of_study": "Computer Science",
                "duration_months": 6,
                "start_date": "2027-06-30",
                "end_date": "2027-01-01",
                "training_interests": "Cloud",
            },
            format="json",
        )

        self.assertEqual(response.status_code, 400)
        self.assertEqual(SIWESApplication.objects.count(), 0)

    def test_student_cannot_read_another_students_siwes_applications(self):
        owner = self.create_user("siwesowner", User.Role.STUDENT)
        another_student = self.create_user("siwesother", User.Role.STUDENT)
        SIWESApplication.objects.create(
            student=owner,
            institution="Example University",
            department="Computing",
            course_of_study="Computer Science",
            duration_months=6,
            start_date="2027-01-01",
            end_date="2027-06-30",
            training_interests="Cloud",
        )
        self.client.force_authenticate(another_student)

        response = self.client.get("/api/v1/portal/siwes-applications/")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["count"], 0)

    def test_instructors_and_staff_without_assignment_see_no_siwes_applications(self):
        for role in (User.Role.INSTRUCTOR, User.Role.STAFF):
            user = self.create_user(f"restricted-{role}", role)
            self.client.force_authenticate(user)
            response = self.client.get("/api/v1/portal/siwes-applications/")
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.data["count"], 0)


class QuotationAPITests(APIBaseTestCase):
    def quotation_payload(self, **overrides):
        return {
            "full_name": "Quote Requester",
            "email": "requester@example.com",
            "phone": "09012345678",
            "category": QuotationRequest.Category.CLOUD_DEVOPS,
            "service": "Azure deployment",
            "requirements": "We need help planning a cloud deployment.",
            **overrides,
        }

    def test_public_quotation_returns_reference_and_persists_request(self):
        response = self.client.post(
            "/api/v1/quotations/",
            self.quotation_payload(),
            format="json",
        )

        self.assertEqual(response.status_code, 201)
        reference = response.data["reference"]
        quotation = QuotationRequest.objects.get(reference=reference)
        self.assertIsNone(quotation.customer)
        self.assertEqual(quotation.status, QuotationRequest.Status.NEW)

    def test_quotation_list_and_detail_are_scoped_to_customer(self):
        owner = self.create_user("quoteowner", User.Role.CUSTOMER)
        other_customer = self.create_user("otherquote", User.Role.CUSTOMER)
        self.client.force_authenticate(owner)
        create_response = self.client.post(
            "/api/v1/quotations/",
            self.quotation_payload(),
            format="json",
        )
        reference = create_response.data["reference"]

        self.assertEqual(self.client.get("/api/v1/quotations/").data["count"], 1)
        self.assertEqual(
            self.client.get(f"/api/v1/quotations/{reference}/").status_code,
            200,
        )

        self.client.force_authenticate(other_customer)
        self.assertEqual(self.client.get("/api/v1/quotations/").data["count"], 0)
        self.assertEqual(
            self.client.get(f"/api/v1/quotations/{reference}/").status_code,
            404,
        )

    def test_only_authorised_administrator_can_change_quotation_status(self):
        quotation = QuotationRequest.objects.create(**self.quotation_payload())
        regular_user = self.create_user("regularquote", User.Role.CUSTOMER)
        self.client.force_authenticate(regular_user)
        denied = self.client.patch(
            f"/api/v1/quotations/{quotation.reference}/status/",
            {"status": QuotationRequest.Status.REVIEWING},
            format="json",
        )
        self.assertEqual(denied.status_code, 403)

        administrator = self.create_user(
            "quoteadmin",
            User.Role.ADMINISTRATOR,
            is_staff=True,
        )
        self.client.force_authenticate(administrator)
        accepted = self.client.patch(
            f"/api/v1/quotations/{quotation.reference}/status/",
            {"status": QuotationRequest.Status.REVIEWING},
            format="json",
        )
        self.assertEqual(accepted.status_code, 200)
        quotation.refresh_from_db()
        self.assertEqual(quotation.status, QuotationRequest.Status.REVIEWING)


class UserAdminAccessTests(APIBaseTestCase):
    def test_staff_role_cannot_manage_users_in_django_admin(self):
        staff_user = self.create_user(
            "ordinary-staff",
            User.Role.STAFF,
            is_staff=True,
        )
        self.client.force_login(staff_user)

        response = self.client.get("/admin/accounts/user/")

        self.assertEqual(response.status_code, 403)

    def test_platform_administrator_can_create_non_superuser_accounts(self):
        administrator = self.create_user(
            "account-admin",
            User.Role.ADMINISTRATOR,
            is_staff=True,
        )
        self.client.force_login(administrator)

        add_page = self.client.get("/admin/accounts/user/add/")
        self.assertEqual(add_page.status_code, 200)
        self.assertNotContains(add_page, 'name="is_superuser"')
        self.assertNotContains(add_page, 'name="is_staff"')

        response = self.client.post(
            "/admin/accounts/user/add/",
            {
                "username": "created-staff",
                "email": "created-staff@example.com",
                "first_name": "Created",
                "last_name": "Staff",
                "role": User.Role.STAFF,
                "password1": "Admin-Created-Password-908!",
                "password2": "Admin-Created-Password-908!",
                "_save": "Save",
            },
        )

        self.assertEqual(response.status_code, 302)
        created = User.objects.get(username="created-staff")
        self.assertEqual(created.role, User.Role.STAFF)
        self.assertFalse(created.is_staff)
        self.assertFalse(created.is_superuser)


class CustomerStudentPortalAPITests(APIBaseTestCase):
    def create_quotation(self, customer, reference_service, status):
        return QuotationRequest.objects.create(
            customer=customer,
            full_name=customer.get_full_name(),
            email=customer.email,
            phone="09012345678",
            category=QuotationRequest.Category.IT_SOLUTIONS,
            service=reference_service,
            requirements="Portal access test request.",
            status=status,
        )

    def create_siwes_application(self, student):
        return SIWESApplication.objects.create(
            student=student,
            institution="Example University",
            department="Computing",
            course_of_study="Computer Science",
            duration_months=6,
            start_date="2027-01-01",
            end_date="2027-06-30",
            training_interests="Cloud infrastructure",
        )

    def test_customer_dashboard_and_enquiry_history_are_owner_scoped(self):
        customer = self.create_user("portal-owner", User.Role.CUSTOMER)
        other_customer = self.create_user("portal-other", User.Role.CUSTOMER)
        own_request = self.create_quotation(
            customer,
            "Own request",
            QuotationRequest.Status.REVIEWING,
        )
        self.create_quotation(
            other_customer,
            "Private other request",
            QuotationRequest.Status.NEW,
        )
        self.client.force_authenticate(customer)

        dashboard = self.client.get("/api/v1/portal/customer/dashboard/")
        enquiry_history = self.client.get("/api/v1/portal/customer/enquiries/")

        self.assertEqual(dashboard.status_code, 200)
        self.assertEqual(dashboard.data["summary"]["enquiries"], 1)
        self.assertEqual(dashboard.data["summary"]["awaitingReview"], 1)
        self.assertEqual(
            [row["reference"] for row in dashboard.data["recentActivity"]],
            [own_request.reference],
        )
        self.assertEqual(enquiry_history.data["count"], 1)
        self.assertEqual(
            enquiry_history.data["results"][0]["reference"],
            own_request.reference,
        )

    def test_customer_can_submit_valid_enquiry_and_invalid_data_is_rejected(self):
        customer = self.create_user("enquiry-customer", User.Role.CUSTOMER)
        self.client.force_authenticate(customer)
        payload = {
            "full_name": customer.get_full_name(),
            "email": customer.email,
            "phone": "09012345678",
            "category": QuotationRequest.Category.CLOUD_DEVOPS,
            "service": "Cloud migration",
            "requirements": "Please advise on a small cloud migration.",
        }

        accepted = self.client.post(
            "/api/v1/portal/customer/enquiries/",
            payload,
            format="json",
        )
        invalid = self.client.post(
            "/api/v1/portal/customer/enquiries/",
            {**payload, "category": "not-a-category", "requirements": ""},
            format="json",
        )

        self.assertEqual(accepted.status_code, 201)
        self.assertEqual(invalid.status_code, 400)
        request = QuotationRequest.objects.get(reference=accepted.data["reference"])
        self.assertEqual(request.customer, customer)
        self.assertEqual(request.service, "Cloud migration")

    def test_customer_quotation_list_only_returns_updated_own_requests(self):
        customer = self.create_user("quote-portal-owner", User.Role.CUSTOMER)
        other_customer = self.create_user("quote-portal-other", User.Role.CUSTOMER)
        own_quote = self.create_quotation(
            customer,
            "Own quote",
            QuotationRequest.Status.QUOTED,
        )
        self.create_quotation(
            other_customer,
            "Private quote",
            QuotationRequest.Status.QUOTED,
        )
        self.create_quotation(
            customer,
            "Not quoted yet",
            QuotationRequest.Status.NEW,
        )
        self.client.force_authenticate(customer)

        response = self.client.get("/api/v1/portal/customer/quotations/")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["count"], 1)
        self.assertEqual(response.data["results"][0]["reference"], own_quote.reference)
        self.assertIn("updated_at", response.data["results"][0])

    def test_student_dashboard_uses_only_real_own_siwes_data(self):
        student = self.create_user("student-dashboard", User.Role.STUDENT)
        other_student = self.create_user("student-dashboard-other", User.Role.STUDENT)
        own_application = self.create_siwes_application(student)
        other_application = self.create_siwes_application(other_student)
        self.client.force_authenticate(student)

        dashboard = self.client.get("/api/v1/portal/student/dashboard/")
        applications = self.client.get("/api/v1/portal/siwes-applications/")
        training = self.client.get("/api/v1/portal/student/training/")
        certification = self.client.get(
            "/api/v1/portal/student/certification-preparation/"
        )

        self.assertEqual(dashboard.status_code, 200)
        self.assertEqual(dashboard.data["siwes"]["totalApplications"], 1)
        self.assertEqual(
            dashboard.data["siwes"]["recentApplications"][0]["reference"],
            own_application.reference,
        )
        self.assertNotEqual(
            dashboard.data["siwes"]["recentApplications"][0]["reference"],
            other_application.reference,
        )
        self.assertEqual(applications.data["count"], 1)
        self.assertEqual(training.data["availablePrograms"], [])
        self.assertEqual(training.data["enrollments"], [])
        self.assertEqual(certification.data["practiceExams"], [])
        self.assertFalse(certification.data["progressAvailable"])

    def test_customer_and_student_portals_reject_other_roles(self):
        customer = self.create_user("role-customer", User.Role.CUSTOMER)
        student = self.create_user("role-student", User.Role.STUDENT)
        customer_paths = (
            "/api/v1/portal/customer/dashboard/",
            "/api/v1/portal/customer/profile/",
            "/api/v1/portal/customer/enquiries/",
            "/api/v1/portal/customer/quotations/",
        )
        student_paths = (
            "/api/v1/portal/student/dashboard/",
            "/api/v1/portal/student/profile/",
            "/api/v1/portal/student/training/",
            "/api/v1/portal/student/certification-preparation/",
        )

        self.client.force_authenticate(student)
        for path in customer_paths:
            self.assertEqual(self.client.get(path).status_code, 403, path)

        self.client.force_authenticate(customer)
        for path in student_paths:
            self.assertEqual(self.client.get(path).status_code, 403, path)

    def test_portal_dashboards_require_an_authenticated_session(self):
        for path in (
            "/api/v1/portal/customer/dashboard/",
            "/api/v1/portal/student/dashboard/",
        ):
            self.assertEqual(self.client.get(path).status_code, 403)

    def test_student_cannot_use_administrator_status_endpoints(self):
        student = self.create_user("student-no-admin", User.Role.STUDENT)
        application = self.create_siwes_application(student)
        self.client.force_authenticate(student)

        response = self.client.patch(
            f"/api/v1/portal/siwes-applications/{application.reference}/status/",
            {"status": SIWESApplication.Status.APPROVED},
            format="json",
        )

        self.assertEqual(response.status_code, 403)


class SIWESWorkflowAPITests(APIBaseTestCase):
    def create_application(self, student):
        return SIWESApplication.objects.create(
            student=student,
            institution="Example University",
            department="Computing",
            course_of_study="Computer Science",
            duration_months=6,
            start_date="2027-01-01",
            end_date="2027-06-30",
            training_interests="Cloud infrastructure",
        )

    def create_administrator(self):
        return self.create_user(
            "siwes-workflow-admin",
            User.Role.ADMINISTRATOR,
            is_staff=True,
        )

    def approve(self, administrator, application):
        self.client.force_authenticate(administrator)
        return self.client.patch(
            f"/api/v1/portal/siwes-applications/{application.reference}/status/",
            {"status": SIWESApplication.Status.APPROVED},
            format="json",
        )

    def assign_placement(self, administrator, application, supervisor):
        payload = {
            "application": application.reference,
            "organization": "Digitaldreamer host organization",
            "role_title": "Cloud trainee",
            "location": "Lagos",
            "start_date": "2027-01-01",
            "end_date": "2027-06-30",
        }
        if supervisor:
            payload["supervisor"] = supervisor.pk
        return self.client.post(
            "/api/v1/portal/siwes-placements/",
            payload,
            format="json",
        )

    def test_information_request_and_student_resubmission_preserve_decision_ownership(self):
        student = self.create_user("siwes-update-student", User.Role.STUDENT)
        other_student = self.create_user("siwes-update-other", User.Role.STUDENT)
        application = self.create_application(student)
        other_application = self.create_application(other_student)
        administrator = self.create_administrator()

        self.client.force_authenticate(administrator)
        missing_detail = self.client.patch(
            f"/api/v1/portal/siwes-applications/{application.reference}/status/",
            {"status": SIWESApplication.Status.AWAITING_INFORMATION},
            format="json",
        )
        requested = self.client.patch(
            f"/api/v1/portal/siwes-applications/{application.reference}/status/",
            {
                "status": SIWESApplication.Status.AWAITING_INFORMATION,
                "information_requested": "Please provide a signed placement letter.",
            },
            format="json",
        )

        self.assertEqual(missing_detail.status_code, 400)
        self.assertEqual(requested.status_code, 200)
        self.client.force_authenticate(student)
        applications = self.client.get("/api/v1/portal/siwes-applications/")
        cannot_change_decision = self.client.patch(
            f"/api/v1/portal/siwes-applications/{application.reference}/status/",
            {"status": SIWESApplication.Status.APPROVED},
            format="json",
        )
        cannot_edit_other = self.client.patch(
            f"/api/v1/portal/siwes-applications/{other_application.reference}/",
            {"training_interests": "Changed by another student"},
            format="json",
        )
        resubmitted = self.client.patch(
            f"/api/v1/portal/siwes-applications/{application.reference}/",
            {"training_interests": "Updated SIWES interests"},
            format="json",
        )

        self.assertEqual(applications.data["results"][0]["information_requested"], "Please provide a signed placement letter.")
        self.assertEqual(cannot_change_decision.status_code, 403)
        self.assertEqual(cannot_edit_other.status_code, 404)
        self.assertEqual(resubmitted.status_code, 200)
        self.assertEqual(resubmitted.data["status"], SIWESApplication.Status.SUBMITTED)
        self.assertEqual(resubmitted.data["information_requested"], "")

    def test_placement_assignment_and_supervisor_progress_are_scoped(self):
        student = self.create_user("placement-owner", User.Role.STUDENT)
        other_student = self.create_user("placement-other", User.Role.STUDENT)
        instructor = self.create_user("placement-supervisor", User.Role.INSTRUCTOR)
        other_instructor = self.create_user("other-supervisor", User.Role.STAFF)
        application = self.create_application(student)
        other_application = self.create_application(other_student)
        administrator = self.create_administrator()

        self.assertEqual(self.approve(administrator, application).status_code, 200)
        placement_response = self.assign_placement(administrator, application, instructor)
        self.assertEqual(placement_response.status_code, 201)
        placement = SIWESPlacement.objects.get(pk=placement_response.data["id"])
        self.assertEqual(
            SIWESApplication.objects.get(pk=application.pk).status,
            SIWESApplication.Status.PLACEMENT_ASSIGNED,
        )
        self.assertEqual(self.approve(administrator, other_application).status_code, 200)
        self.client.force_authenticate(administrator)
        other_placement_response = self.assign_placement(
            administrator,
            other_application,
            other_instructor,
        )
        self.assertEqual(other_placement_response.status_code, 201)

        self.client.force_authenticate(student)
        owned_application = self.client.get("/api/v1/portal/siwes-applications/")
        other_placement = self.client.get(
            f"/api/v1/portal/siwes-placements/{other_placement_response.data['id']}/"
        )
        self.assertEqual(owned_application.data["count"], 1)
        self.assertEqual(
            owned_application.data["results"][0]["placement"]["organization"],
            "Digitaldreamer host organization",
        )
        self.assertEqual(
            owned_application.data["results"][0]["placement"]["supervisor"]["email"],
            instructor.email,
        )
        self.assertEqual(other_placement.status_code, 404)

        self.client.force_authenticate(administrator)
        started = self.client.patch(
            f"/api/v1/portal/siwes-applications/{application.reference}/status/",
            {"status": SIWESApplication.Status.IN_PROGRESS},
            format="json",
        )
        self.assertEqual(started.status_code, 200)
        self.client.force_authenticate(instructor)
        update = self.client.post(
            f"/api/v1/portal/siwes-placements/{placement.pk}/updates/",
            {"update_text": "The student completed the first placement review."},
            format="json",
        )
        unassigned_update = self.client.post(
            f"/api/v1/portal/siwes-placements/{other_placement_response.data['id']}/updates/",
            {"update_text": "Unauthorized progress update."},
            format="json",
        )
        self.assertEqual(update.status_code, 201)
        self.assertEqual(unassigned_update.status_code, 403)
        self.client.force_authenticate(student)
        visible_updates = self.client.get(
            f"/api/v1/portal/siwes-placements/{placement.pk}/updates/"
        )
        student_write = self.client.post(
            f"/api/v1/portal/siwes-placements/{placement.pk}/updates/",
            {"update_text": "Student tries to edit supervisor progress."},
            format="json",
        )
        self.assertEqual(visible_updates.data[0]["update_text"], "The student completed the first placement review.")
        self.assertEqual(student_write.status_code, 403)

    def test_unapproved_or_customer_supervisor_cannot_receive_a_placement(self):
        student = self.create_user("placement-pending", User.Role.STUDENT)
        customer = self.create_user("placement-customer", User.Role.CUSTOMER)
        administrator = self.create_administrator()
        application = self.create_application(student)
        self.client.force_authenticate(administrator)

        unapproved = self.assign_placement(administrator, application, None)
        self.assertEqual(unapproved.status_code, 400)
        self.assertEqual(self.approve(administrator, application).status_code, 200)
        invalid_supervisor = self.assign_placement(administrator, application, customer)

        self.assertEqual(invalid_supervisor.status_code, 400)
        self.assertFalse(SIWESPlacement.objects.filter(application=application).exists())
