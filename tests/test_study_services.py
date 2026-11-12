
from datetime import date

from src.study_services import (
    add_study_session,
    get_study_schedule,
    update_study_session_status,
)


def test_study_session_lifecycle():
    # Use a student already present in the database.
    import sqlite3
    from pathlib import Path

    db_path = Path(__file__).resolve().parents[1] / "student.db"

    with sqlite3.connect(db_path) as connection:
        student = connection.execute(
            "SELECT id FROM students ORDER BY id LIMIT 1"
        ).fetchone()

    assert student is not None, "Create a student before running this test."
    student_id = student[0]

    result = add_study_session(
        student_id=student_id,
        title="Test AI Revision",
        study_date=date.today().isoformat(),
        start_time="18:00",
        duration_minutes=45,
        notes="Automated test",
    )

    assert result["success"] is True
    session_id = result["session_id"]

    schedule = get_study_schedule(
        student_id,
        date.today().isoformat(),
    )

    assert any(item["id"] == session_id for item in schedule)

    updated = update_study_session_status(session_id, "Completed")
    assert updated["success"] is True

    schedule = get_study_schedule(
        student_id,
        date.today().isoformat(),
    )

    session = next(item for item in schedule if item["id"] == session_id)
    assert session["status"] == "Completed"

    with sqlite3.connect(db_path) as connection:
        connection.execute(
            "DELETE FROM study_sessions WHERE id = ?",
            (session_id,),
        )
