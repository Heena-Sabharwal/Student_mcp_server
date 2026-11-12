
from mcp.server.fastmcp import FastMCP

from src.services import (
    add_student,
    add_subject,
    record_attendance,
    get_attendance_percentage,
    add_assignment,
    get_upcoming_assignments,
    add_marks,
    get_marks,
    get_average_percentage,
    add_note,
    search_notes,
)

from src.study_services import (
    add_study_session,
    get_study_schedule,
    update_study_session_status,
)

mcp = FastMCP("Student AI Assistant")


@mcp.tool()
def create_student(name: str, email: str) -> dict:
    """Create a student record using their name and unique email."""
    try:
        student_id = add_student(name, email)
        return {"success": True, "student_id": student_id}
    except Exception as exc:
        return {"success": False, "error": str(exc)}


@mcp.tool()
def create_subject(name: str, credits: int) -> dict:
    """Create an academic subject with its credit value."""
    try:
        subject_id = add_subject(name, credits)
        return {"success": True, "subject_id": subject_id}
    except Exception as exc:
        return {"success": False, "error": str(exc)}


@mcp.tool()
def check_attendance(student_id: int, subject_id: int) -> dict:
    """Calculate attendance percentage for a student in a subject."""
    try:
        return get_attendance_percentage(student_id, subject_id)
    except Exception as exc:
        return {"error": str(exc)}


@mcp.tool()
def mark_attendance(
    student_id: int,
    subject_id: int,
    attendance_date: str,
    status: str,
) -> dict:
    """Record Present or Absent attendance for a student on YYYY-MM-DD."""
    try:
        record_id = record_attendance(
            student_id, subject_id, attendance_date, status
        )
        return {"success": True, "attendance_id": record_id}
    except Exception as exc:
        return {"success": False, "error": str(exc)}


@mcp.tool()
def create_assignment(
    student_id: int,
    title: str,
    deadline: str,
) -> dict:
    """Create an assignment with a deadline in YYYY-MM-DD format."""
    try:
        assignment_id = add_assignment(student_id, title, deadline)
        return {"success": True, "assignment_id": assignment_id}
    except Exception as exc:
        return {"success": False, "error": str(exc)}


@mcp.tool()
def list_upcoming_assignments(student_id: int):
    """Get upcoming assignments for a student."""
    try:
        assignments = get_upcoming_assignments(student_id)
        return assignments
    except Exception as e:
        return {"error": str(e)}


@mcp.tool()
def record_marks(
    student_id: int,
    subject_id: int,
    score: float,
    max_score: float,
    semester: int,
) -> dict:
    """Record marks for a student in a subject and semester."""
    try:
        mark_id = add_marks(
            student_id, subject_id, score, max_score, semester
        )
        return {"success": True, "mark_id": mark_id}
    except Exception as exc:
        return {"success": False, "error": str(exc)}


@mcp.tool()
def view_marks(student_id: int, semester: int | None = None) -> list:
    """View a student's marks, optionally filtered by semester."""
    try:
        return get_marks(student_id, semester)
    except Exception as exc:
        return [{"error": str(exc)}]


@mcp.tool()
def calculate_average_percentage(
    student_id: int,
    semester: int | None = None,
) -> dict:
    """Calculate weighted marks percentage, not official CGPA."""
    try:
        percentage = get_average_percentage(student_id, semester)
        return {"average_percentage": percentage}
    except Exception as exc:
        return {"error": str(exc)}


@mcp.tool()
def save_note(student_id: int, title: str, content: str) -> dict:
    """Save a student's study note."""
    try:
        note_id = add_note(student_id, title, content)
        return {"success": True, "note_id": note_id}
    except Exception as exc:
        return {"success": False, "error": str(exc)}


@mcp.tool()
def find_notes(student_id: int, keyword: str) -> list:
    """Search a student's notes by a keyword in the title or content."""
    try:
        return search_notes(student_id, keyword)
    except Exception as exc:
        return [{"error": str(exc)}]


@mcp.tool()
def schedule_study_session(
    student_id: int,
    title: str,
    study_date: str,
    start_time: str = "",
    duration_minutes: int = 60,
    subject_id: int | None = None,
    notes: str = "",
) -> dict:
    """Schedule a study session for a student."""
    return add_study_session(
        student_id=student_id,
        title=title,
        study_date=study_date,
        start_time=start_time,
        duration_minutes=duration_minutes,
        subject_id=subject_id,
        notes=notes,
    )


@mcp.tool()
def get_study_schedule_tool(
    student_id: int,
    study_date: str = "",
) -> list:
    """Get a student's schedule for a date, or upcoming study sessions."""
    return get_study_schedule(
        student_id,
        study_date or None,
    )


@mcp.tool()
def update_study_session(
    session_id: int,
    status: str,
) -> dict:
    """Mark a study session Planned, Completed, or Skipped."""
    return update_study_session_status(session_id, status)

if __name__ == "__main__":
    mcp.run()
