from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from rest_framework.test import APIClient

from apps.accounts.models import StudentProfile

from .models import (
    AttendanceRecord,
    Course,
    CourseAssignment,
    CourseModule,
    Enrolment,
    Lesson,
    LessonProgress,
    TrainingProgramme,
    TrainingSchedule,
)

User = get_user_model()


class TrainingAPITests(TestCase):
    def setUp(self):
        self.client = APIClient()

    def create_user(self, username, role, *, is_staff=False):
        user = User.objects.create_user(
            username=username,
            email=f"{username}@example.com",
            password="Secure-Test-Password-908!",
            first_name=username.title(),
            last_name="Tester",
            role=role,
            is_staff=is_staff,
        )
        if role == User.Role.STUDENT:
            StudentProfile.objects.create(user=user)
        return user

    def create_admin(self):
        return self.create_user(
            "training-admin",
            User.Role.ADMINISTRATOR,
            is_staff=True,
        )

    def create_programme(self, **overrides):
        values = {
            "title": "Cloud Engineering Programme",
            "description": "A managed training programme.",
            "category": TrainingProgramme.Category.CLOUD_DEVOPS,
            "duration": "12 weeks",
            "delivery_method": TrainingProgramme.DeliveryMethod.ONLINE,
            "is_active": True,
            "is_published": True,
        }
        values.update(overrides)
        return TrainingProgramme.objects.create(**values)

    def create_course(self, programme, **overrides):
        values = {
            "programme": programme,
            "title": "Cloud Fundamentals",
            "description": "A course description.",
            "learning_objectives": "Understand cloud concepts.",
            "duration_hours": 40,
            "level": Course.Level.BEGINNER,
            "is_published": True,
        }
        values.update(overrides)
        return Course.objects.create(**values)

    def create_enrolment(self, student, course, status=Enrolment.Status.APPROVED):
        return Enrolment.objects.create(
            student=student,
            course=course,
            status=status,
        )

    def test_students_only_see_published_training_and_customers_are_denied(self):
        programme = self.create_programme()
        self.create_programme(
            title="Draft programme",
            is_published=False,
        )
        course = self.create_course(programme)
        self.create_course(
            programme,
            title="Draft course",
            is_published=False,
        )
        student = self.create_user("catalog-student", User.Role.STUDENT)
        self.client.force_authenticate(student)

        programmes = self.client.get("/api/v1/training/programmes/")
        courses = self.client.get("/api/v1/training/courses/")

        self.assertEqual(programmes.status_code, 200)
        self.assertEqual([row["id"] for row in programmes.data["results"]], [programme.pk])
        self.assertEqual(courses.status_code, 200)
        self.assertEqual([row["id"] for row in courses.data["results"]], [course.pk])

        customer = self.create_user("catalog-customer", User.Role.CUSTOMER)
        self.client.force_authenticate(customer)
        self.assertEqual(self.client.get("/api/v1/training/programmes/").status_code, 403)
        self.assertEqual(self.client.get("/api/v1/training/enrolments/").status_code, 403)

    def test_administrator_can_create_programme_course_modules_and_lessons(self):
        administrator = self.create_admin()
        self.client.force_authenticate(administrator)
        programme_response = self.client.post(
            "/api/v1/training/admin/programmes/",
            {
                "title": "DevOps Engineering",
                "description": "Programme created by an administrator.",
                "category": TrainingProgramme.Category.CLOUD_DEVOPS,
                "duration": "10 weeks",
                "delivery_method": TrainingProgramme.DeliveryMethod.HYBRID,
                "maximum_students": 20,
                "is_active": True,
                "is_published": True,
            },
            format="json",
        )

        self.assertEqual(programme_response.status_code, 201)
        programme = TrainingProgramme.objects.get(pk=programme_response.data["id"])
        course_response = self.client.post(
            "/api/v1/training/admin/courses/",
            {
                "programme": programme.pk,
                "title": "Container Operations",
                "description": "A published course.",
                "learning_objectives": "Operate containers safely.",
                "duration_hours": 24,
                "level": Course.Level.INTERMEDIATE,
                "is_published": True,
            },
            format="json",
        )
        self.assertEqual(course_response.status_code, 201)
        course = Course.objects.get(pk=course_response.data["id"])

        module_response = self.client.post(
            f"/api/v1/training/admin/courses/{course.pk}/modules/",
            {"title": "Container basics", "description": "First module.", "position": 1},
            format="json",
        )
        self.assertEqual(module_response.status_code, 201)
        module = CourseModule.objects.get(pk=module_response.data["id"])
        lesson_response = self.client.post(
            f"/api/v1/training/admin/modules/{module.pk}/lessons/",
            {
                "title": "Images and containers",
                "position": 1,
                "text_content": "Learning material entered by an administrator.",
            },
            format="json",
        )
        self.assertEqual(lesson_response.status_code, 201)

        rejected_file = self.client.post(
            f"/api/v1/training/admin/modules/{module.pk}/lessons/",
            {
                "title": "Invalid attachment",
                "position": 2,
                "pdf_document": SimpleUploadedFile(
                    "not-a-pdf.pdf",
                    b"not a PDF",
                    content_type="application/pdf",
                ),
            },
            format="multipart",
        )
        self.assertEqual(rejected_file.status_code, 400)
        self.assertEqual(Lesson.objects.count(), 1)

    def test_enrolment_is_owner_scoped_duplicate_safe_and_capacity_checked(self):
        programme = self.create_programme(maximum_students=1)
        course = self.create_course(programme, maximum_students=1)
        first_student = self.create_user("first-student", User.Role.STUDENT)
        second_student = self.create_user("second-student", User.Role.STUDENT)

        self.client.force_authenticate(first_student)
        first_request = self.client.post(
            "/api/v1/training/enrolments/",
            {"course": course.slug, "request_note": "Please review my request."},
            format="json",
        )
        duplicate = self.client.post(
            "/api/v1/training/enrolments/",
            {"course": course.slug},
            format="json",
        )
        self.assertEqual(first_request.status_code, 201)
        self.assertEqual(first_request.data["status"], Enrolment.Status.PENDING)
        self.assertEqual(duplicate.status_code, 400)

        self.client.force_authenticate(second_student)
        second_request = self.client.post(
            "/api/v1/training/enrolments/",
            {"course": course.slug},
            format="json",
        )
        self.assertEqual(second_request.status_code, 201)

        administrator = self.create_admin()
        self.client.force_authenticate(administrator)
        first_enrolment = Enrolment.objects.get(student=first_student, course=course)
        second_enrolment = Enrolment.objects.get(student=second_student, course=course)
        approved = self.client.patch(
            f"/api/v1/training/admin/enrolments/{first_enrolment.pk}/status/",
            {"status": Enrolment.Status.APPROVED},
            format="json",
        )
        at_capacity = self.client.patch(
            f"/api/v1/training/admin/enrolments/{second_enrolment.pk}/status/",
            {"status": Enrolment.Status.APPROVED},
            format="json",
        )
        self.assertEqual(approved.status_code, 200)
        self.assertEqual(at_capacity.status_code, 400)
        self.assertEqual(second_enrolment.__class__.objects.get(pk=second_enrolment.pk).status, Enrolment.Status.PENDING)

        self.client.force_authenticate(first_student)
        own_enrolments = self.client.get("/api/v1/training/enrolments/")
        self.assertEqual(own_enrolments.status_code, 200)
        self.assertEqual(len(own_enrolments.data), 1)
        self.assertEqual(own_enrolments.data[0]["student_name"], first_student.get_full_name())

    def test_course_material_requires_approved_enrolment(self):
        programme = self.create_programme()
        course = self.create_course(programme)
        module = CourseModule.objects.create(course=course, title="Module", position=1)
        Lesson.objects.create(
            module=module,
            title="Lesson",
            position=1,
            text_content="Real lesson material.",
        )
        student = self.create_user("materials-student", User.Role.STUDENT)
        enrolment = self.create_enrolment(
            student,
            course,
            status=Enrolment.Status.PENDING,
        )
        self.client.force_authenticate(student)

        denied = self.client.get(f"/api/v1/training/courses/{course.slug}/content/")
        self.assertEqual(denied.status_code, 403)
        enrolment.status = Enrolment.Status.APPROVED
        enrolment.save(update_fields=("status",))
        allowed = self.client.get(f"/api/v1/training/courses/{course.slug}/content/")

        self.assertEqual(allowed.status_code, 200)
        self.assertEqual(allowed.data["modules"][0]["lessons"][0]["text_content"], "Real lesson material.")

    def test_instructor_attendance_is_limited_to_assigned_course_and_students_cannot_edit(self):
        programme = self.create_programme()
        course = self.create_course(programme)
        student = self.create_user("attendance-student", User.Role.STUDENT)
        instructor = self.create_user("course-instructor", User.Role.INSTRUCTOR)
        unassigned = self.create_user("unassigned-instructor", User.Role.INSTRUCTOR)
        assignment = CourseAssignment.objects.create(
            course=course,
            user=instructor,
            can_manage_attendance=True,
        )
        enrolment = self.create_enrolment(student, course)
        schedule = TrainingSchedule.objects.create(
            course=course,
            date="2027-02-01",
            start_time="09:00",
            end_time="10:00",
            instructor=instructor,
        )

        self.client.force_authenticate(unassigned)
        denied = self.client.post(
            f"/api/v1/training/instructor/attendance/{schedule.pk}/",
            [{"enrolment": enrolment.pk, "status": AttendanceRecord.Status.PRESENT}],
            format="json",
        )
        self.assertEqual(denied.status_code, 403)

        self.client.force_authenticate(instructor)
        recorded = self.client.post(
            f"/api/v1/training/instructor/attendance/{schedule.pk}/",
            [{"enrolment": enrolment.pk, "status": AttendanceRecord.Status.LATE}],
            format="json",
        )
        self.assertEqual(recorded.status_code, 200)
        self.assertEqual(recorded.data[0]["status"], AttendanceRecord.Status.LATE)

        self.client.force_authenticate(student)
        own_attendance = self.client.get("/api/v1/training/attendance/")
        cannot_edit = self.client.post(
            f"/api/v1/training/instructor/attendance/{schedule.pk}/",
            [{"enrolment": enrolment.pk, "status": AttendanceRecord.Status.ABSENT}],
            format="json",
        )
        self.assertEqual(own_attendance.status_code, 200)
        self.assertEqual(own_attendance.data["results"][0]["status"], AttendanceRecord.Status.LATE)
        self.assertEqual(cannot_edit.status_code, 403)
        self.assertTrue(assignment.can_manage_attendance)

    def test_progress_uses_recorded_lessons_and_attendance_and_admin_controls_completion(self):
        programme = self.create_programme()
        course = self.create_course(programme)
        module = CourseModule.objects.create(course=course, title="Progress module", position=1)
        lesson = Lesson.objects.create(
            module=module,
            title="Progress lesson",
            position=1,
            text_content="Actual learning material.",
        )
        student = self.create_user("progress-student", User.Role.STUDENT)
        enrolment = self.create_enrolment(
            student,
            course,
            status=Enrolment.Status.PENDING,
        )
        self.client.force_authenticate(student)
        pending_progress = self.client.get("/api/v1/training/progress/")
        self.assertEqual(pending_progress.status_code, 200)
        self.assertEqual(pending_progress.data, [])

        administrator = self.create_admin()
        self.client.force_authenticate(administrator)
        approved = self.client.patch(
            f"/api/v1/training/admin/enrolments/{enrolment.pk}/status/",
            {"status": Enrolment.Status.APPROVED},
            format="json",
        )
        self.assertEqual(approved.status_code, 200)

        incomplete = self.client.patch(
            f"/api/v1/training/admin/enrolments/{enrolment.pk}/status/",
            {"status": Enrolment.Status.ACTIVE},
            format="json",
        )
        self.assertEqual(incomplete.status_code, 200)

        schedule = TrainingSchedule.objects.create(
            course=course,
            date="2027-02-02",
            start_time="09:00",
            end_time="10:00",
        )
        AttendanceRecord.objects.create(
            schedule=schedule,
            enrolment=enrolment,
            status=AttendanceRecord.Status.PRESENT,
            recorded_by=administrator,
        )

        not_completed = self.client.patch(
            f"/api/v1/training/admin/enrolments/{enrolment.pk}/status/",
            {"status": Enrolment.Status.COMPLETED},
            format="json",
        )
        self.assertEqual(not_completed.status_code, 400)

        self.client.force_authenticate(student)
        marked = self.client.put(
            f"/api/v1/training/lessons/{lesson.pk}/progress/",
            {"status": LessonProgress.Status.COMPLETED},
            format="json",
        )
        progress = self.client.get("/api/v1/training/progress/")
        self.assertEqual(marked.status_code, 200)
        self.assertEqual(progress.data[0]["lesson_completion_percentage"], 100.0)
        self.assertEqual(progress.data[0]["attendance_percentage"], 100.0)

        self.client.force_authenticate(administrator)
        completed = self.client.patch(
            f"/api/v1/training/admin/enrolments/{enrolment.pk}/status/",
            {"status": Enrolment.Status.COMPLETED},
            format="json",
        )
        self.assertEqual(completed.status_code, 200)
