
import sqlite3
from datetime import date, datetime
from pathlib import Path

DB_PATH = Path(__file__).resolve().parent.parent / "student.db"


def add_study_session(
    student_id: int,
    title: str,
    study_date: str,
    start_time: str = "",
    duration_minutes: int = 60,
    subject_id: int | None = None,
    notes: str = "",
) -> dict:
    """Save a planned study session."""

    try:
        if not title.strip():
            return {"success": False, "error": "Title cannot be empty."}

        try:
            date.fromisoformat(study_date)
        except (ValueError, TypeError):
            return {
                "success": False,
                "error": "Invalid date. Use YYYY-MM-DD."
            }

        if start_time:
            try:
                datetime.strptime(start_time, "%H:%M")
            except ValueError:
                return {
                    "success": False,
                    "error": "Invalid time. Use HH:MM in 24-hour format."
                }

        if duration_minutes <= 0:
            return {
                "success": False,
                "error": "Duration must be greater than zero."
            }

        with sqlite3.connect(DB_PATH) as connection:
            student = connection.execute(
                "SELECT id FROM students WHERE id = ?",
                (student_id,),
            ).fetchone()

            if not student:
                return {
                    "success": False,
                    "error": f"Student {student_id} does not exist."
                }

            if subject_id is not None:
                subject = connection.execute(
                    "SELECT id FROM subjects WHERE id = ?",
                    (subject_id,),
                ).fetchone()

                if not subject:
                    return {
                        "success": False,
                        "error": f"Subject {subject_id} does not exist."
                    }

            cursor = connection.execute(
                """
                INSERT INTO study_sessions (
                    student_id, title, subject_id, study_date,
                    start_time, duration_minutes, status, notes
                )
                VALUES (?, ?, ?, ?, ?, ?, 'Planned', ?)
                """,
                (
                    student_id,
                    title.strip(),
                    subject_id,
                    study_date,
                    start_time or None,
                    duration_minutes,
                    notes.strip(),
                ),
            )

            session_id = cursor.lastrowid

        return {
            "success": True,
            "session_id": session_id,
            "title": title.strip(),
            "study_date": study_date,
            "start_time": start_time or "Not specified",
            "duration_minutes": duration_minutes,
            "status": "Planned",
        }

    except sqlite3.Error as exc:
        return {"success": False, "error": str(exc)}


def get_study_schedule(
    student_id: int,
    study_date: str | None = None,
) -> list:
    """Get a student's sessions for a date, or all upcoming sessions."""

    if study_date is not None:
        try:
            date.fromisoformat(study_date)
        except (ValueError, TypeError):
            return [{"error": "Invalid date. Use YYYY-MM-DD."}]

    with sqlite3.connect(DB_PATH) as connection:
        connection.row_factory = sqlite3.Row

        if study_date:
            rows = connection.execute(
                """
                SELECT id, title, subject_id, study_date, start_time,
                       duration_minutes, status, notes
                FROM study_sessions
                WHERE student_id = ? AND study_date = ?
                ORDER BY start_time, id
                """,
                (student_id, study_date),
            ).fetchall()
        else:
            rows = connection.execute(
                """
                SELECT id, title, subject_id, study_date, start_time,
                       duration_minutes, status, notes
                FROM study_sessions
                WHERE student_id = ? AND study_date >= ?
                ORDER BY study_date, start_time, id
                """,
                (student_id, date.today().isoformat()),
            ).fetchall()

        return [dict(row) for row in rows]


def update_study_session_status(
    session_id: int,
    status: str,
) -> dict:
    """Update a session to Planned, Completed, or Skipped."""

    allowed_statuses = {"Planned", "Completed", "Skipped"}

    if status not in allowed_statuses:
        return {
            "success": False,
            "error": "Status must be Planned, Completed, or Skipped."
        }

    with sqlite3.connect(DB_PATH) as connection:
        cursor = connection.execute(
            """
            UPDATE study_sessions
            SET status = ?
            WHERE id = ?
            """,
            (status, session_id),
        )

        if cursor.rowcount == 0:
            return {
                "success": False,
                "error": f"Study session {session_id} was not found."
            }

    return {
        "success": True,
        "session_id": session_id,
        "status": status,
    }
