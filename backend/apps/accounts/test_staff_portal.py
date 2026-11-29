from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.test import TestCase
from rest_framework.test import APIClient

from apps.training.models import (
    Course,
    Enrolment,
    TrainingProgramme,
    TrainingSchedule,
)

from .models import SIWESApplication, SIWESPlacement

User = get_user_model()


class StaffPortalAPITests(TestCase):
    def setUp(self):
        self.client = APIClient()

    def create_user(self, username, role, *, is_staff=False):
        return User.objects.create_user(
            username=username,
            email=f"{username}@example.com",
            password="Secure-Test-Password-908!",
            first_name=username.title(),
            last_name="Tester",
            role=role,
            is_staff=is_staff,
        )

    def create_programme(self):
        return TrainingProgramme.objects.create(
            title="Workforce training programme",
            description="Real programme for staff portal tests.",
            category=TrainingProgramme.Category.CLOUD_DEVOPS,
            duration="8 weeks",
            delivery_method=TrainingProgramme.DeliveryMethod.ONLINE,
            is_active=True,
            is_published=True,
        )

    def create_course(self, programme):
        return Course.objects.create(
            programme=programme,
            title="Workforce operations course",
            description="Real course for staff portal tests.",
            duration_hours=24,
            level=Course.Level.BEGINNER,
            is_published=True,
        )

    def grant(self, user, *permission_codes):
        permissions = [
            Permission.objects.get(
                content_type__app_label=app_label,
                codename=codename,
            )
            for app_label, codename in permission_codes
        ]
        user.user_permissions.add(*permissions)
        return User.objects.get(pk=user.pk)

    def create_application(self, student):
        return SIWESApplication.objects.create(
            student=student,
            institution="Example Technical University",
            department="Computing",
            course_of_study="Software Engineering",
            duration_months=6,
            start_date="2027-01-01",
            end_date="2027-07-01",
            training_interests="Cloud infrastructure",
        )

    def test_staff_access_is_permission_scoped_and_student_search_is_limited(self):
        staff = self.create_user("operations-staff", User.Role.STAFF)
        student = self.create_user("managed-student", User.Role.STUDENT)
        customer = self.create_user("unrelated-customer", User.Role.CUSTOMER)
        programme = self.create_programme()
        course = self.create_course(programme)
        enrolment = Enrolment.objects.create(
            student=student,
            course=course,
            status=Enrolment.Status.ACTIVE,
        )

        self.client.force_authenticate(staff)
        dashboard_without_permissions = self.client.get("/api/v1/staff/dashboard/")
        students_without_permission = self.client.get("/api/v1/staff/students/")
        self.assertEqual(dashboard_without_permissions.status_code, 200)
        self.assertEqual(dashboard_without_permissions.data["summary"], {})
        self.assertFalse(
            dashboard_without_permissions.data["permissions"]["view_students"]
        )
        self.assertEqual(students_without_permission.status_code, 403)

        staff = self.grant(
            staff,
            ("accounts", "view_user"),
            ("training", "view_enrolment"),
        )
        self.client.force_authenticate(staff)
        dashboard = self.client.get("/api/v1/staff/dashboard/")
        students = self.client.get(
            "/api/v1/staff/students/",
            {"search": "managed", "course": course.slug, "enrolment_status": "active"},
        )

        self.assertEqual(dashboard.status_code, 200)
        self.assertEqual(dashboard.data["summary"]["student_accounts"], 1)
        self.assertEqual(dashboard.data["summary"]["customer_accounts"], 1)
        self.assertEqual(students.status_code, 200)
        self.assertEqual(students.data["count"], 1)
        self.assertEqual(students.data["results"][0]["id"], student.pk)
        self.assertEqual(students.data["results"][0]["profile"], None)
        self.assertNotEqual(students.data["results"][0]["id"], customer.pk)
        self.assertNotIn("permissions", students.data["results"][0])

        no_training_permission = User.objects.create_user(
            username="profile-only-staff",
            email="profile-only-staff@example.com",
            password="Secure-Test-Password-908!",
            role=User.Role.STAFF,
        )
        no_training_permission = self.grant(
            no_training_permission,
            ("accounts", "view_user"),
        )
        self.client.force_authenticate(no_training_permission)
        forbidden_filter = self.client.get(
            "/api/v1/staff/students/",
            {"course": course.slug},
        )
        self.assertEqual(forbidden_filter.status_code, 403)
        self.assertTrue(Enrolment.objects.filter(pk=enrolment.pk).exists())

    def test_staff_enrolment_review_requires_view_and_change_permissions(self):
        staff = self.create_user("enrolment-reviewer", User.Role.STAFF)
        student = self.create_user("enrolment-applicant", User.Role.STUDENT)
        course = self.create_course(self.create_programme())
        enrolment = Enrolment.objects.create(
            student=student,
            course=course,
            status=Enrolment.Status.PENDING,
        )
        staff = self.grant(staff, ("training", "view_enrolment"))
        self.client.force_authenticate(staff)

        listing = self.client.get("/api/v1/staff/enrolments/", {"status": "pending"})
        denied_update = self.client.patch(
            f"/api/v1/staff/enrolments/{enrolment.pk}/status/",
            {"status": Enrolment.Status.APPROVED},
            format="json",
        )
        admin_endpoint_denied = self.client.patch(
            f"/api/v1/training/admin/enrolments/{enrolment.pk}/status/",
            {"status": Enrolment.Status.APPROVED},
            format="json",
        )
        self.assertEqual(listing.status_code, 200)
        self.assertEqual(listing.data["count"], 1)
        self.assertEqual(denied_update.status_code, 403)
        self.assertEqual(admin_endpoint_denied.status_code, 403)

        staff = self.grant(staff, ("training", "change_enrolment"))
        self.client.force_authenticate(staff)
        approved = self.client.patch(
            f"/api/v1/staff/enrolments/{enrolment.pk}/status/",
            {
                "status": Enrolment.Status.APPROVED,
                "decision_note": "Application reviewed.",
            },
            format="json",
        )
        self.assertEqual(approved.status_code, 200)
        self.assertEqual(approved.data["status"], Enrolment.Status.APPROVED)
        self.assertEqual(approved.data["decision_note"], "Application reviewed.")
        self.assertNotIn("payment", approved.data)

    def test_staff_can_review_siwes_and_create_authorized_placements(self):
        staff = self.create_user("siwes-reviewer", User.Role.STAFF)
        supervisor = self.create_user("siwes-supervisor", User.Role.INSTRUCTOR)
        student = self.create_user("siwes-applicant", User.Role.STUDENT)
        application = self.create_application(student)
        staff = self.grant(
            staff,
            ("accounts", "view_siwesapplication"),
            ("accounts", "review_siwes_applications"),
        )
        self.client.force_authenticate(staff)

        applications = self.client.get(
            "/api/v1/staff/siwes/applications/",
            {"status": SIWESApplication.Status.SUBMITTED},
        )
        reviewed = self.client.patch(
            f"/api/v1/staff/siwes/applications/{application.reference}/status/",
            {"status": SIWESApplication.Status.APPROVED},
            format="json",
        )
        self.assertEqual(applications.status_code, 200)
        self.assertEqual(applications.data["count"], 1)
        self.assertEqual(
            applications.data["results"][0]["student_email"],
            student.email,
        )
        self.assertEqual(reviewed.status_code, 200)
        self.assertEqual(reviewed.data["status"], SIWESApplication.Status.APPROVED)

        staff = self.grant(
            staff,
            ("accounts", "view_siwesplacement"),
            ("accounts", "add_siwesplacement"),
        )
        self.client.force_authenticate(staff)
        created = self.client.post(
            "/api/v1/staff/siwes/placements/",
            {
                "application": application.reference,
                "organization": "Digitaldreamer partner",
                "role_title": "Cloud trainee",
                "location": "Lagos",
                "start_date": "2027-01-01",
                "end_date": "2027-07-01",
                "supervisor": supervisor.pk,
            },
            format="json",
        )
        self.assertEqual(created.status_code, 201)
        placements = self.client.get("/api/v1/staff/siwes/placements/")
        self.assertEqual(placements.status_code, 200)
        self.assertEqual(placements.data["count"], 1)
        self.assertEqual(
            placements.data["results"][0]["application_reference"],
            application.reference,
        )
        self.assertEqual(
            placements.data["results"][0]["student_name"],
            student.get_full_name(),
        )

    def test_staff_placement_updates_cannot_reassign_the_application(self):
        staff = self.create_user("placement-manager", User.Role.STAFF)
        student = self.create_user("placement-student", User.Role.STUDENT)
        other_student = self.create_user("other-placement-student", User.Role.STUDENT)
        application = self.create_application(student)
        application.status = SIWESApplication.Status.APPROVED
        application.save(update_fields=("status",))
        record = SIWESPlacement.objects.create(
            application=application,
            organization="Placement provider",
            start_date="2027-01-01",
            end_date="2027-07-01",
            created_by=staff,
        )
        other_application = self.create_application(other_student)
        other_application.status = SIWESApplication.Status.APPROVED
        other_application.save(update_fields=("status",))
        staff = self.grant(
            staff,
            ("accounts", "view_siwesplacement"),
            ("accounts", "change_siwesplacement"),
        )
        self.client.force_authenticate(staff)

        updated = self.client.patch(
            f"/api/v1/staff/siwes/placements/{record.pk}/",
            {
                "organization": "Updated placement provider",
                "application": other_application.reference,
            },
            format="json",
        )

        self.assertEqual(updated.status_code, 200)
        record.refresh_from_db()
        self.assertEqual(record.organization, "Updated placement provider")
        self.assertEqual(record.application_id, application.pk)

    def test_staff_schedule_actions_require_individual_permissions(self):
        staff = self.create_user("schedule-coordinator", User.Role.STAFF)
        programme = self.create_programme()
        course = self.create_course(programme)
        schedule = TrainingSchedule.objects.create(
            course=course,
            date="2027-03-01",
            start_time="09:00",
            end_time="10:00",
        )
        staff = self.grant(staff, ("training", "view_trainingschedule"))
        self.client.force_authenticate(staff)

        schedules = self.client.get("/api/v1/staff/schedules/")
        denied_update = self.client.patch(
            f"/api/v1/staff/schedules/{schedule.pk}/",
            {"location": "Room 3"},
            format="json",
        )
        self.assertEqual(schedules.status_code, 200)
        self.assertEqual(schedules.data["count"], 1)
        self.assertEqual(denied_update.status_code, 403)

        staff = self.grant(staff, ("training", "change_trainingschedule"))
        self.client.force_authenticate(staff)
        updated = self.client.patch(
            f"/api/v1/staff/schedules/{schedule.pk}/",
            {"location": "Room 3"},
            format="json",
        )
        self.assertEqual(updated.status_code, 200)
        self.assertEqual(updated.data["location"], "Room 3")

    def test_customers_and_students_cannot_access_staff_portal(self):
        for role in (User.Role.CUSTOMER, User.Role.STUDENT):
            user = self.create_user(f"not-staff-{role}", role)
            self.client.force_authenticate(user)

            dashboard = self.client.get("/api/v1/staff/dashboard/")
            student_records = self.client.get("/api/v1/staff/students/")

            self.assertEqual(dashboard.status_code, 403)
            self.assertEqual(student_records.status_code, 403)

    def test_unauthenticated_users_cannot_access_staff_endpoints(self):
        self.assertEqual(
            self.client.get("/api/v1/staff/dashboard/").status_code,
            403,
        )
        self.assertEqual(
            self.client.get("/api/v1/staff/enrolments/").status_code,
            403,
        )
