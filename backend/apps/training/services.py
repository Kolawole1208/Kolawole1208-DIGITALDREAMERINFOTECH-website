from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from .models import (
    AttendanceRecord,
    Course,
    Enrolment,
    Lesson,
    LessonProgress,
    TrainingProgramme,
)

CAPACITY_STATUSES = (Enrolment.Status.APPROVED, Enrolment.Status.ACTIVE)
COURSE_ACCESS_STATUSES = (
    Enrolment.Status.APPROVED,
    Enrolment.Status.ACTIVE,
    Enrolment.Status.COMPLETED,
)


def _capacity_error(course):
    programme = course.programme
    if course.maximum_students is not None:
        active_in_course = course.enrolments.filter(status__in=CAPACITY_STATUSES).count()
        if active_in_course >= course.maximum_students:
            raise ValidationError({"course": "This course has reached its enrolment capacity."})

    if programme.maximum_students is not None:
        active_in_programme = (
            Enrolment.objects.filter(
                course__programme=programme,
                status__in=CAPACITY_STATUSES,
            )
            .values("student_id")
            .distinct()
            .count()
        )
        if active_in_programme >= programme.maximum_students:
            raise ValidationError(
                {"course": "This training programme has reached its student capacity."}
            )


def _check_enrolment_window(course):
    programme = course.programme
    today = timezone.localdate()
    if (
        not programme.is_active
        or not programme.is_published
        or programme.archived_at is not None
        or not course.is_published
    ):
        raise ValidationError({"course": "This course is not open for enrolment."})
    if programme.registration_deadline and today > programme.registration_deadline:
        raise ValidationError({"course": "The registration deadline has passed."})
    if programme.available_end_date and today > programme.available_end_date:
        raise ValidationError({"course": "This programme is no longer available."})


@transaction.atomic
def request_enrolment(student, course, request_note=""):
    programme = TrainingProgramme.objects.select_for_update().get(
        pk=course.programme_id
    )
    locked_course = Course.objects.select_for_update().select_related("programme").get(
        pk=course.pk
    )
    locked_course.programme = programme
    _check_enrolment_window(locked_course)
    if Enrolment.objects.filter(student=student, course=locked_course).exists():
        raise ValidationError({"course": "An enrolment request already exists for this course."})
    _capacity_error(locked_course)
    return Enrolment.objects.create(
        student=student,
        course=locked_course,
        status=Enrolment.Status.PENDING,
        request_note=request_note,
    )


@transaction.atomic
def change_enrolment_status(enrolment_id, actor, new_status, decision_note=""):
    enrolment = Enrolment.objects.select_related("course").get(pk=enrolment_id)
    TrainingProgramme.objects.select_for_update().get(pk=enrolment.course.programme_id)
    enrolment = Enrolment.objects.select_for_update().select_related(
        "course__programme"
    ).get(pk=enrolment_id)
    transitions = {
        Enrolment.Status.PENDING: {
            Enrolment.Status.APPROVED,
            Enrolment.Status.REJECTED,
        },
        Enrolment.Status.APPROVED: {Enrolment.Status.ACTIVE},
        Enrolment.Status.ACTIVE: {Enrolment.Status.COMPLETED},
    }
    if new_status not in transitions.get(enrolment.status, set()):
        raise ValidationError(
            {"status": f"Cannot change enrolment from {enrolment.status} to {new_status}."}
        )
    if new_status == Enrolment.Status.APPROVED:
        _check_enrolment_window(enrolment.course)
        _capacity_error(enrolment.course)
    if new_status == Enrolment.Status.COMPLETED:
        total_lessons = Lesson.objects.filter(
            module__course=enrolment.course
        ).count()
        completed_lessons = LessonProgress.objects.filter(
            enrolment=enrolment,
            lesson__module__course=enrolment.course,
            status=LessonProgress.Status.COMPLETED,
        ).count()
        if total_lessons == 0 or completed_lessons < total_lessons:
            raise ValidationError(
                {
                    "status": (
                        "A course can be completed only after all of its lessons "
                        "have recorded completion."
                    )
                }
            )

    enrolment.status = new_status
    enrolment.decision_note = decision_note
    enrolment.reviewed_by = actor
    enrolment.reviewed_at = timezone.now()
    enrolment.save(
        update_fields=(
            "status",
            "decision_note",
            "reviewed_by",
            "reviewed_at",
            "updated_at",
        )
    )
    return enrolment


@transaction.atomic
def withdraw_enrolment(enrolment):
    enrolment = Enrolment.objects.select_for_update().get(pk=enrolment.pk)
    if enrolment.status not in {Enrolment.Status.PENDING, Enrolment.Status.APPROVED}:
        raise ValidationError(
            {"status": "Only pending or approved enrolments can be withdrawn by a student."}
        )
    enrolment.status = Enrolment.Status.WITHDRAWN
    enrolment.save(update_fields=("status", "updated_at"))
    return enrolment


def course_progress(enrolment):
    lessons = Lesson.objects.filter(module__course=enrolment.course)
    total_lessons = lessons.count()
    completed_lessons = LessonProgress.objects.filter(
        enrolment=enrolment,
        lesson__in=lessons,
        status=LessonProgress.Status.COMPLETED,
    ).count()
    lesson_percentage = (
        round(completed_lessons * 100 / total_lessons, 1)
        if total_lessons
        else None
    )

    attendance = AttendanceRecord.objects.filter(enrolment=enrolment).exclude(
        status=AttendanceRecord.Status.EXCUSED
    )
    attendance_total = attendance.count()
    attended = attendance.filter(
        status__in=(AttendanceRecord.Status.PRESENT, AttendanceRecord.Status.LATE)
    ).count()
    attendance_percentage = (
        round(attended * 100 / attendance_total, 1)
        if attendance_total
        else None
    )
    return {
        "course_id": enrolment.course_id,
        "course_title": enrolment.course.title,
        "enrolment_status": enrolment.status,
        "lesson_progress_available": total_lessons > 0,
        "lessons_completed": completed_lessons,
        "lessons_total": total_lessons,
        "lesson_completion_percentage": lesson_percentage,
        "attendance_available": attendance_total > 0,
        "attendance_percentage": attendance_percentage,
    }
