"""MCP tool registry. Existing tool names and argument signatures are retained."""
from mcp.server.fastmcp import FastMCP
from src import services as s
from src import study_services as study
from src.database import initialize_database

mcp = FastMCP('Student AI Assistant')


def write_result(operation, id_key, *args):
    try:
        return {'success':True,id_key:operation(*args)}
    except Exception as exc:
        return {'success':False,'error':str(exc)}


@mcp.tool()
def create_student(name: str, email: str) -> dict:
    """Create a student with a name and unique email address."""
    return write_result(s.add_student,'student_id',name,email)


@mcp.tool()
def create_subject(name: str, credits: int) -> dict:
    """Create a subject or return its existing ID if its credits match."""
    return write_result(s.add_subject,'subject_id',name,credits)


@mcp.tool()
def check_attendance(student_id: int, subject_id: int) -> dict:
    """Get attendance counts and percentage for a subject. Zero classes means no records."""
    return s.get_attendance_percentage(student_id,subject_id)


@mcp.tool()
def mark_attendance(student_id: int, subject_id: int, attendance_date: str, status: str) -> dict:
    """Record one class as Present or Absent on YYYY-MM-DD; do not retry blindly."""
    return write_result(s.record_attendance,'attendance_id',student_id,subject_id,attendance_date,status)


@mcp.tool()
def create_assignment(student_id: int, title: str, deadline: str) -> dict:
    """Create a pending assignment with a deadline in YYYY-MM-DD format."""
    return write_result(s.add_assignment,'assignment_id',student_id,title,deadline)


@mcp.tool()
def list_upcoming_assignments(student_id: int) -> list:
    """List pending assignments due today or in the future. Empty means none."""
    return s.get_upcoming_assignments(student_id)


@mcp.tool()
def record_marks(student_id: int, subject_id: int, score: float, max_score: float, semester: int) -> dict:
    """Record marks for one assessment in a subject and semester."""
    return write_result(s.add_marks,'mark_id',student_id,subject_id,score,max_score,semester)


@mcp.tool()
def view_marks(student_id: int, semester: int | None = None) -> list:
    """List numerical assessment marks, optionally filtered by semester. Not letter grades."""
    return s.get_marks(student_id,semester)


@mcp.tool()
def calculate_average_percentage(student_id: int, semester: int | None = None) -> dict:
    """Calculate weighted marks percentage, not CGPA; zero may mean no marks exist."""
    return {'average_percentage':s.get_average_percentage(student_id,semester)}


@mcp.tool()
def save_note(student_id: int, title: str, content: str) -> dict:
    """Save a text study note for a student."""
    return write_result(s.add_note,'note_id',student_id,title,content)


@mcp.tool()
def find_notes(student_id: int, keyword: str) -> list:
    """Search a student's notes by literal keyword; empty keyword lists all notes."""
    return s.search_notes(student_id,keyword)


@mcp.tool()
def schedule_study_session(student_id: int, title: str, study_date: str, start_time: str = '', duration_minutes: int = 60, subject_id: int | None = None, notes: str = '') -> dict:
    """Schedule a study session for YYYY-MM-DD, optionally at a 24-hour HH:MM time."""
    return study.add_study_session(student_id,title,study_date,start_time,duration_minutes,subject_id,notes)


@mcp.tool()
def get_study_schedule_tool(student_id: int, study_date: str = '') -> list:
    """Get a student's sessions on YYYY-MM-DD, or upcoming sessions when date is omitted."""
    return study.get_study_schedule(student_id,study_date or None)


@mcp.tool()
def update_study_session(session_id: int, status: str, student_id: int | None = None) -> dict:
    """Set a session to Planned, Completed or Skipped; supply student_id to check ownership."""
    return study.update_study_session_status(session_id,status,student_id)


@mcp.tool()
def get_student_profile(student_id: int) -> dict:
    """Read saved student name, institution, current semester and year. Missing fields are null."""
    return s.get_student_profile(student_id)


@mcp.tool()
def list_subjects(query: str = '') -> list:
    """Find subject IDs by name in the shared subject catalogue. Check ambiguous matches."""
    return s.list_subjects(query)


@mcp.tool()
def get_semester_grades(student_id: int, semester: int | None = None) -> list:
    """Retrieve recorded semester letter grades, credits and grade points; not raw marks."""
    return s.get_semester_grades(student_id,semester)


@mcp.tool()
def get_academic_gpa(student_id: int, semester: int | None = None) -> dict:
    """Get credit-weighted CGPA across recorded grades and semester SGPAs; provide a semester for SGPA only. Missing grades yield null, not zero."""
    return s.get_gpa(student_id,semester)


@mcp.tool()
def get_timetable(student_id: int, semester: int | None = None) -> list:
    """Read active timetable entries for saved current semester or specified semester. Weekday 0 is Monday."""
    return s.get_timetable(student_id,semester)


@mcp.tool()
def list_assignments(student_id: int, status: str = 'All') -> list:
    """List all, Pending, Completed or Overdue assignments, including past deadlines."""
    return s.get_assignments(student_id,status)


@mcp.tool()
def update_assignment_status(student_id: int, assignment_id: int, status: str) -> dict:
    """Set a student's own assignment to Pending or Completed after identifying its ID."""
    return s.set_assignment_status(student_id,assignment_id,status)


@mcp.tool()
def required_attendance(student_id: int, subject_id: int, target_percentage: float = 75) -> dict:
    """Calculate consecutive future classes to attend to reach a target percentage below 100."""
    return s.get_required_attendance(student_id,subject_id,target_percentage)


if __name__ == '__main__':
    initialize_database()
    mcp.run()
