
from uuid import uuid4

from src.services import (
    add_student,
    add_subject,
    record_attendance,
    get_attendance_percentage,
)


def test_attendance_calculation():
    uid = uuid4().hex
    student_id = add_student("Test Student", f"test_{uid}@example.com")
    subject_id = add_subject(f"Test Subject {uid}", 4)

    record_attendance(student_id, subject_id, "2026-10-12", "Present")
    record_attendance(student_id, subject_id, "2026-10-13", "Present")
    record_attendance(student_id, subject_id, "2026-10-14", "Absent")

    result = get_attendance_percentage(student_id, subject_id)

    assert result["total_classes"] == 3
    assert result["attended_classes"] == 2
    assert result["percentage"] == 66.67
