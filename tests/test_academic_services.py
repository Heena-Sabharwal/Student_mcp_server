
from uuid import uuid4

from src.services import (
    add_student,
    add_subject,
    add_marks,
    get_marks,
    get_average_percentage,
    add_note,
    search_notes,
)


def test_marks_and_notes():
    uid = uuid4().hex
    student_id = add_student(
        "Academic Test Student",
        f"academic_{uid}@example.com",
    )
    subject_id = add_subject(f"Mathematics {uid}", 4)

    add_marks(student_id, subject_id, 80, 100, 1)

    marks = get_marks(student_id, 1)
    assert len(marks) == 1
    assert marks[0]["score"] == 80
    assert get_average_percentage(student_id, 1) == 80.0

    add_note(student_id, "Exam Revision", "Revise calculus")

    results = search_notes(student_id, "calculus")
    assert len(results) == 1
    assert results[0]["title"] == "Exam Revision"
