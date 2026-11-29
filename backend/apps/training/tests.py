from datetime import timedelta

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.utils import timezone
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

    def test_instructor_dashboard_students_and_schedules_are_assignment_scoped(self):
        programme = self.create_programme()
        assigned_course = self.create_course(programme)
        other_course = self.create_course(programme, title="Other assigned course")
        student = self.create_user("assigned-student", User.Role.STUDENT)
        other_student = self.create_user("other-assigned-student", User.Role.STUDENT)
        instructor = self.create_user("assigned-instructor", User.Role.INSTRUCTOR)
        other_instructor = self.create_user("other-instructor", User.Role.INSTRUCTOR)
        CourseAssignment.objects.create(course=assigned_course, user=instructor)
        CourseAssignment.objects.create(course=other_course, user=other_instructor)
        enrolment = self.create_enrolment(student, assigned_course, Enrolment.Status.ACTIVE)
        self.create_enrolment(other_student, other_course, Enrolment.Status.ACTIVE)

        module = CourseModule.objects.create(
            course=assigned_course,
            title="Actual module",
            position=1,
        )
        lesson = Lesson.objects.create(
            module=module,
            title="Actual lesson",
            position=1,
            text_content="Real lesson material.",
        )
        LessonProgress.objects.create(
            enrolment=enrolment,
            lesson=lesson,
            status=LessonProgress.Status.COMPLETED,
            updated_by=student,
        )
        today = timezone.localdate()
        upcoming_schedule = TrainingSchedule.objects.create(
            course=assigned_course,
            date=today + timedelta(days=1),
            start_time="09:00",
            end_time="10:00",
            instructor=instructor,
        )
        past_schedule = TrainingSchedule.objects.create(
            course=assigned_course,
            date=today - timedelta(days=1),
            start_time="09:00",
            end_time="10:00",
            instructor=instructor,
        )
        for day in range(2, 12):
            TrainingSchedule.objects.create(
                course=assigned_course,
                date=today + timedelta(days=day),
                start_time="09:00",
                end_time="10:00",
                instructor=instructor,
            )
        other_schedule = TrainingSchedule.objects.create(
            course=other_course,
            date=today + timedelta(days=1),
            start_time="11:00",
            end_time="12:00",
            instructor=other_instructor,
        )

        self.client.force_authenticate(instructor)
        dashboard = self.client.get("/api/v1/training/instructor/dashboard/")
        students = self.client.get("/api/v1/training/instructor/students/")
        schedules = self.client.get("/api/v1/training/instructor/schedules/")

        self.assertEqual(dashboard.status_code, 200)
        self.assertEqual(dashboard.data["summary"]["assigned_courses"], 1)
        self.assertEqual(dashboard.data["summary"]["enrolled_students"], 1)
        self.assertEqual(dashboard.data["summary"]["upcoming_classes"], 11)
        self.assertEqual(len(dashboard.data["upcoming_classes"]), 10)
        self.assertEqual(dashboard.data["summary"]["attendance_needing_attention"], 1)
        self.assertEqual(
            [course["id"] for course in dashboard.data["courses"]],
            [assigned_course.pk],
        )
        self.assertEqual(dashboard.data["course_progress"][0]["completed_lessons"], 1)
        self.assertEqual(len(dashboard.data["attendance_attention"]), 1)
        self.assertEqual(students.status_code, 200)
        self.assertEqual(students.data["count"], 1)
        self.assertEqual(students.data["results"][0]["student_id"], student.pk)
        self.assertEqual(students.data["results"][0]["progress"]["lessons_completed"], 1)
        self.assertEqual(schedules.status_code, 200)
        schedule_ids = {row["id"] for row in schedules.data["results"]}
        self.assertEqual(len(schedule_ids), 12)
        self.assertIn(upcoming_schedule.pk, schedule_ids)
        self.assertIn(past_schedule.pk, schedule_ids)
        self.assertNotIn(other_schedule.pk, schedule_ids)

        self.client.force_authenticate(other_instructor)
        other_dashboard = self.client.get("/api/v1/training/instructor/dashboard/")
        self.assertEqual(other_dashboard.status_code, 200)
        self.assertEqual(
            [course["id"] for course in other_dashboard.data["courses"]],
            [other_course.pk],
        )

    def test_instructor_can_manage_materials_only_in_assigned_courses(self):
        programme = self.create_programme()
        assigned_course = self.create_course(programme)
        other_course = self.create_course(programme, title="Unassigned material course")
        instructor = self.create_user("materials-instructor", User.Role.INSTRUCTOR)
        unassigned = self.create_user("materials-unassigned", User.Role.INSTRUCTOR)
        CourseAssignment.objects.create(course=assigned_course, user=instructor)

        self.client.force_authenticate(instructor)
        module_response = self.client.post(
            f"/api/v1/training/instructor/courses/{assigned_course.pk}/modules/",
            {"title": "Instructor module", "description": "Lesson grouping.", "position": 1},
            format="json",
        )
        self.assertEqual(module_response.status_code, 201)
        module = CourseModule.objects.get(pk=module_response.data["id"])
        lesson_response = self.client.post(
            f"/api/v1/training/instructor/modules/{module.pk}/lessons/",
            {
                "title": "Instructor lesson",
                "position": 1,
                "text_content": "Real instructor-created material.",
            },
            format="json",
        )
        self.assertEqual(lesson_response.status_code, 201)
        content = self.client.get(
            f"/api/v1/training/courses/{assigned_course.slug}/content/"
        )
        self.assertEqual(content.status_code, 200)
        self.assertEqual(
            content.data["modules"][0]["lessons"][0]["title"],
            "Instructor lesson",
        )

        self.client.force_authenticate(unassigned)
        denied_modules = self.client.get(
            f"/api/v1/training/instructor/courses/{assigned_course.pk}/modules/"
        )
        denied_other_course = self.client.post(
            f"/api/v1/training/instructor/courses/{other_course.pk}/modules/",
            {"title": "Unauthorized", "position": 1},
            format="json",
        )
        denied_lesson = self.client.patch(
            f"/api/v1/training/instructor/lessons/{lesson_response.data['id']}/",
            {"text_content": "Unauthorized change."},
            format="json",
        )
        self.assertEqual(denied_modules.status_code, 404)
        self.assertEqual(denied_other_course.status_code, 404)
        self.assertEqual(denied_lesson.status_code, 404)

    def test_assigned_instructor_can_view_but_not_edit_unapproved_attendance(self):
        programme = self.create_programme()
        course = self.create_course(programme)
        student = self.create_user("readonly-attendance-student", User.Role.STUDENT)
        instructor = self.create_user("readonly-attendance-instructor", User.Role.INSTRUCTOR)
        CourseAssignment.objects.create(course=course, user=instructor)
        enrolment = self.create_enrolment(student, course)
        schedule = TrainingSchedule.objects.create(
            course=course,
            date=timezone.localdate(),
            start_time="09:00",
            end_time="10:00",
            instructor=instructor,
        )

        self.client.force_authenticate(instructor)
        attendance = self.client.get(
            f"/api/v1/training/instructor/attendance/{schedule.pk}/"
        )
        update = self.client.post(
            f"/api/v1/training/instructor/attendance/{schedule.pk}/",
            [{"enrolment": enrolment.pk, "status": AttendanceRecord.Status.PRESENT}],
            format="json",
        )

        self.assertEqual(attendance.status_code, 200)
        self.assertEqual(attendance.data, [])
        self.assertEqual(update.status_code, 403)

    def test_instructor_progress_writes_require_assignment_permission(self):
        programme = self.create_programme()
        course = self.create_course(programme)
        module = CourseModule.objects.create(course=course, title="Progress", position=1)
        lesson = Lesson.objects.create(
            module=module,
            title="Progress lesson",
            position=1,
            text_content="Real lesson material.",
        )
        student = self.create_user("instructor-progress-student", User.Role.STUDENT)
        instructor = self.create_user("instructor-progress", User.Role.INSTRUCTOR)
        unassigned = self.create_user("instructor-progress-other", User.Role.INSTRUCTOR)
        assignment = CourseAssignment.objects.create(course=course, user=instructor)
        enrolment = self.create_enrolment(student, course)
        payload = {
            "enrolment": enrolment.pk,
            "lesson": lesson.pk,
            "status": LessonProgress.Status.COMPLETED,
        }

        self.client.force_authenticate(instructor)
        visible = self.client.get("/api/v1/training/instructor/progress/")
        denied_update = self.client.post(
            "/api/v1/training/instructor/progress/",
            payload,
            format="json",
        )
        self.assertEqual(visible.status_code, 200)
        self.assertEqual(visible.data["results"], [])
        self.assertEqual(denied_update.status_code, 403)

        assignment.can_manage_progress = True
        assignment.save(update_fields=("can_manage_progress",))
        allowed_update = self.client.post(
            "/api/v1/training/instructor/progress/",
            payload,
            format="json",
        )
        self.assertEqual(allowed_update.status_code, 200)
        self.assertEqual(allowed_update.data["status"], LessonProgress.Status.COMPLETED)

        pending_student = self.create_user(
            "instructor-progress-pending-student",
            User.Role.STUDENT,
        )
        pending_enrolment = self.create_enrolment(
            pending_student,
            course,
            Enrolment.Status.PENDING,
        )
        pending_update = self.client.post(
            "/api/v1/training/instructor/progress/",
            {**payload, "enrolment": pending_enrolment.pk},
            format="json",
        )
        self.assertEqual(pending_update.status_code, 400)

        self.client.force_authenticate(unassigned)
        other_progress = self.client.get("/api/v1/training/instructor/progress/")
        self.assertEqual(other_progress.status_code, 200)
        self.assertEqual(other_progress.data["results"], [])

    def test_instructor_dashboard_rejects_unauthenticated_and_non_instructor_roles(self):
        response = self.client.get("/api/v1/training/instructor/dashboard/")
        self.assertEqual(response.status_code, 403)

        for role in (User.Role.CUSTOMER, User.Role.STUDENT, User.Role.STAFF):
            user = self.create_user(f"not-instructor-{role}", role)
            self.client.force_authenticate(user)
            response = self.client.get("/api/v1/training/instructor/dashboard/")
            self.assertEqual(response.status_code, 403)
