
from datetime import date
from src.database import get_connection


def add_student(name, email):
    with get_connection() as conn:
        cursor = conn.execute(
            "INSERT INTO students (name, email) VALUES (?, ?)",
            (name, email),
        )
        return cursor.lastrowid


def add_subject(name, credits):
    name = " ".join(name.strip().split())

    if not name:
        raise ValueError("Subject name cannot be empty")

    if credits <= 0:
        raise ValueError("Credits must be greater than zero")

    with get_connection() as conn:
        conn.execute(
            """
            INSERT OR IGNORE INTO subjects (name, credits)
            VALUES (?, ?)
            """,
            (name, credits),
        )

        row = conn.execute(
            """
            SELECT id
            FROM subjects
            WHERE name = ? COLLATE NOCASE
            LIMIT 1
            """,
            (name,),
        ).fetchone()

        return row["id"]


def record_attendance(student_id, subject_id, attendance_date, status):
    if status not in ("Present", "Absent"):
        raise ValueError("Status must be Present or Absent")

    with get_connection() as conn:
        cursor = conn.execute(
            """INSERT INTO attendance
               (student_id, subject_id, date, status)
               VALUES (?, ?, ?, ?)""",
            (student_id, subject_id, attendance_date, status),
        )
        return cursor.lastrowid


def get_attendance_percentage(student_id, subject_id):
    with get_connection() as conn:
        result = conn.execute(
            """
            SELECT COUNT(*) AS total,
                   SUM(CASE WHEN status = 'Present' THEN 1 ELSE 0 END)
                       AS attended
            FROM attendance
            WHERE student_id = ? AND subject_id = ?
            """,
            (student_id, subject_id),
        ).fetchone()

    total = result["total"]
    attended = result["attended"] or 0

    return {
        "total_classes": total,
        "attended_classes": attended,
        "percentage": round(attended / total * 100, 2) if total else 0.0,
    }


def add_assignment(student_id, title, deadline):
    date.fromisoformat(deadline)

    with get_connection() as conn:
        cursor = conn.execute(
            """INSERT INTO assignments (student_id, title, deadline)
               VALUES (?, ?, ?)""",
            (student_id, title, deadline),
        )
        return cursor.lastrowid


def get_upcoming_assignments(student_id):
    today = date.today().isoformat()

    with get_connection() as conn:
        rows = conn.execute(
            """
            SELECT id, title, deadline, status
            FROM assignments
            WHERE student_id = ?
              AND status = 'Pending'
              AND deadline >= ?
            ORDER BY deadline ASC
            """,
            (student_id, today),
        ).fetchall()

    return [dict(row) for row in rows]


def add_marks(student_id, subject_id, score, max_score, semester):
    if max_score <= 0:
        raise ValueError("Maximum score must be positive")
    if score < 0 or score > max_score:
        raise ValueError("Score must be between 0 and maximum score")
    if semester <= 0:
        raise ValueError("Semester must be positive")

    with get_connection() as conn:
        cursor = conn.execute(
            """
            INSERT INTO marks
                (student_id, subject_id, score, max_score, semester)
            VALUES (?, ?, ?, ?, ?)
            """,
            (student_id, subject_id, score, max_score, semester),
        )
        return cursor.lastrowid


def get_marks(student_id, semester=None):
    query = """
        SELECT s.name AS subject, m.score, m.max_score, m.semester
        FROM marks m
        JOIN subjects s ON s.id = m.subject_id
        WHERE m.student_id = ?
    """
    params = [student_id]

    if semester is not None:
        query += " AND m.semester = ?"
        params.append(semester)

    query += " ORDER BY m.semester, s.name"

    with get_connection() as conn:
        rows = conn.execute(query, params).fetchall()

    return [dict(row) for row in rows]


def get_average_percentage(student_id, semester=None):
    query = """
        SELECT SUM(score) AS total_score,
               SUM(max_score) AS total_max
        FROM marks
        WHERE student_id = ?
    """
    params = [student_id]

    if semester is not None:
        query += " AND semester = ?"
        params.append(semester)

    with get_connection() as conn:
        result = conn.execute(query, params).fetchone()

    total_max = result["total_max"] or 0
    total_score = result["total_score"] or 0

    if total_max == 0:
        return 0.0

    return round(total_score / total_max * 100, 2)


def add_note(student_id, title, content):
    with get_connection() as conn:
        cursor = conn.execute(
            """
            INSERT INTO notes (student_id, title, content)
            VALUES (?, ?, ?)
            """,
            (student_id, title, content),
        )
        return cursor.lastrowid


def search_notes(student_id, keyword):
    with get_connection() as conn:
        rows = conn.execute(
            """
            SELECT id, title, content
            FROM notes
            WHERE student_id = ?
              AND (title LIKE ? OR content LIKE ?)
            ORDER BY id DESC
            """,
            (student_id, f"%{keyword}%", f"%{keyword}%"),
        ).fetchall()

    return [dict(row) for row in rows]

def get_required_attendance(student_id, subject_id, target_percentage=75):
    if not 0 < target_percentage < 100:
        raise ValueError("Target percentage must be between 0 and 100")

    attendance = get_attendance_percentage(student_id, subject_id)

    total = attendance["total_classes"]
    attended = attendance["attended_classes"]
    current_percentage = attendance["percentage"]

    if total == 0:
        return {
            "total_classes": 0,
            "attended_classes": 0,
            "current_percentage": 0.0,
            "target_percentage": target_percentage,
            "classes_needed": 0,
            "message": "Record attendance first."
        }

    if current_percentage >= target_percentage:
        return {
            "total_classes": total,
            "attended_classes": attended,
            "current_percentage": current_percentage,
            "target_percentage": target_percentage,
            "classes_needed": 0,
            "message": "You have reached your target. Attend future classes to maintain it."
        }

    from math import ceil

    classes_needed = ceil(
        (target_percentage * total - 100 * attended)
        / (100 - target_percentage)
    )

    return {
        "total_classes": total,
        "attended_classes": attended,
        "current_percentage": current_percentage,
        "target_percentage": target_percentage,
        "classes_needed": classes_needed,
        "message": f"Attend the next {classes_needed} classes consecutively to reach your target."
    }

