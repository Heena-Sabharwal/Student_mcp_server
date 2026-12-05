import json
import re
import sqlite3
from pathlib import Path
from datetime import date as dt_date, datetime, timedelta

import ollama
import streamlit as st

from mcp_client import call_tool_sync

# -------------------- Configuration --------------------

MODEL = "llama3.2:1b"

# Internal database profile for this single-user local app.
# The student ID is kept internally for existing SQLite/MCP relationships,
# but the user no longer needs to enter it in the interface or chat.
ACTIVE_STUDENT_ID = 18

# Profile data is stored separately so existing academic tables and MCP tools stay intact.
from src.study_services import DB_PATH

SYSTEM_PROMPT = """
You are Student AI Assistant.

Help students understand academic records, attendance, assignments,
marks, subjects, and study notes.

Answer general questions naturally and concisely.
Never invent academic records, names, email addresses, or IDs.
Never claim an action succeeded unless a real database/tool result confirms it.
You may update the user's own profile email or contact only when they explicitly request a change and provide the new value. Use the profile-update handler; do not claim an update without its success result.
Do not invent profile or academic information.
Never output raw JSON schemas or function definitions.
"""


# -------------------- Page Setup --------------------

st.set_page_config(
    page_title="Student AI Assistant",
    page_icon="🎓",
    layout="wide",
)

st.title("🎓 Student AI Assistant")
st.caption("Local AI • MCP Server • SQLite Database")


# -------------------- Sidebar Navigation --------------------

if "current_page" not in st.session_state:
    st.session_state.current_page = "AI Chat"

with st.sidebar:
    st.title("🎓 Student AI Assistant")

    if st.button("▦  Dashboard", use_container_width=True):
        st.session_state.current_page = "Dashboard"

    if st.button("💬  AI Chat", use_container_width=True):
        st.session_state.current_page = "AI Chat"

# -------------------- Result Formatting --------------------

def parse_tool_result(result):
    """Convert MCP output into displayable records."""

    if isinstance(result, dict):
        return [result]

    if isinstance(result, list):
        return result

    text_result = str(result).strip()

    if not text_result:
        return []

    try:
        parsed = json.loads(text_result)

        if isinstance(parsed, list):
            return parsed

        if isinstance(parsed, dict):
            return [parsed]

        return [{"Result": parsed}]

    except (json.JSONDecodeError, TypeError):
        return [{"Result": text_result}]


def display_results(result):
    """Display records in readable containers."""

    records = parse_tool_result(result)

    if not records:
        st.info("No records were returned.")
        return

    for record in records:
        if not isinstance(record, dict):
            st.write(str(record))
            continue

        with st.container(border=True):
            for key, value in record.items():
                label = str(key).replace("_", " ").title()

                if value is None or value == "":
                    value = "Not provided"

                st.markdown(f"**{label}:** {value}")



# -------------------- Personal Profile Storage --------------------


def ensure_profile_table():
    """Create and initialize the profile table without changing other tables."""
    with sqlite3.connect(DB_PATH) as connection:
        connection.execute("""
            CREATE TABLE IF NOT EXISTS student_profile (
                student_id INTEGER PRIMARY KEY,
                full_name TEXT,
                date_of_birth TEXT,
                email TEXT,
                contact TEXT,
                institution TEXT,
                current_year INTEGER,
                current_semester INTEGER,
                semester_start_date TEXT,
                updated_at TEXT DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY(student_id) REFERENCES students(id)
            )
        """)

        connection.execute(
            """
            INSERT OR IGNORE INTO student_profile (student_id)
            VALUES (?)
            """,
            (ACTIVE_STUDENT_ID,),
        )

        # Use the existing student name only when no profile name exists.
        try:
            row = connection.execute(
                "SELECT name FROM students WHERE id = ?",
                (ACTIVE_STUDENT_ID,),
            ).fetchone()

            if row and row[0]:
                connection.execute(
                    """
                    UPDATE student_profile
                    SET full_name = COALESCE(NULLIF(full_name, ''), ?)
                    WHERE student_id = ?
                    """,
                    (row[0], ACTIVE_STUDENT_ID),
                )
        except sqlite3.OperationalError:
            pass

        connection.commit()



def get_profile():
    ensure_profile_table()
    with sqlite3.connect(DB_PATH) as connection:
        connection.row_factory = sqlite3.Row
        row = connection.execute(
            "SELECT * FROM student_profile WHERE student_id = ?",
            (ACTIVE_STUDENT_ID,),
        ).fetchone()
        return dict(row) if row else {}


def calculate_age(dob_text):
    if not dob_text:
        return None
    try:
        dob = dt_date.fromisoformat(dob_text)
        today = dt_date.today()
        if dob > today:
            return None
        return today.year - dob.year - ((today.month, today.day) < (dob.month, dob.day))
    except (TypeError, ValueError):
        return None


def add_months(day, months):
    month_index = day.month - 1 + months
    year = day.year +month_index // 12
    month = month_index % 12 + 1
    import calendar
    day_number = min(day.day, calendar.monthrange(year, month)[1])
    return dt_date(year, month, day_number)


def refresh_semester_from_date(profile):
    """Advance by six-month periods only when a semester start date is configured."""
    start_text = profile.get("semester_start_date")
    semester = profile.get("current_semester")
    if not start_text or not semester:
        return profile
    try:
        start = dt_date.fromisoformat(start_text)
        today = dt_date.today()
        if start > today:
            return profile
        periods = 0
        while add_months(start, (periods + 1) * 6) <= today:
            periods += 1
        if periods:
            new_semester = int(semester) + periods
            new_start = add_months(start, periods * 6).isoformat()
            new_year = ((new_semester - 1) // 2) + 1
            with sqlite3.connect(DB_PATH) as connection:
                connection.execute(
                    "UPDATE student_profile SET current_semester = ?, current_year = ?, semester_start_date = ?, updated_at = CURRENT_TIMESTAMP WHERE student_id = ?",
                    (new_semester, new_year, new_start, ACTIVE_STUDENT_ID),
                )
            return get_profile()
    except (TypeError, ValueError):
        pass
    return profile



def update_profile_field(field, value):
    """Validate and save one explicitly requested profile field."""
    allowed_fields = {
        "name": "full_name",
        "dob": "date_of_birth",
        "email": "email",
        "contact": "contact",
        "institution": "institution",
        "year": "current_year",
        "semester": "current_semester",
    }

    if field not in allowed_fields:
        return "That profile field is not supported."

    value = str(value).strip()

    if not value:
        return "Please provide a value to save."

    column = allowed_fields[field]

    if field == "name":
        if len(value) > 100:
            return "Please enter a name shorter than 100 characters."
        saved_value = value

    elif field == "dob":
        parsed_date = None

        for fmt in (
            "%d %B %Y",
            "%d %b %Y",
            "%d-%m-%Y",
            "%d/%m/%Y",
            "%Y-%m-%d",
        ):
            try:
                parsed_date = datetime.strptime(value, fmt).date()
                break
            except ValueError:
                continue

        if parsed_date is None:
            return (
                "I couldn't understand that date. Try "
                "'26 August 2004' or '26-08-2004'."
            )

        if parsed_date > dt_date.today():
            return "Date of birth cannot be in the future."

        saved_value = parsed_date.isoformat()

    elif field == "email":
        if not re.fullmatch(
            r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}",
            value,
        ):
            return "Please provide a valid email address."

        saved_value = value

    elif field == "contact":
        digits = re.sub(r"\D", "", value)

        if not 7 <= len(digits) <= 15:
            return "Please provide a contact number with 7–15 digits."

        saved_value = value

    elif field == "institution":
        if len(value) > 200:
            return "Please enter an institution name shorter than 200 characters."

        saved_value = value

    elif field in ("year", "semester"):
        match = re.search(r"\d+", value)

        if not match:
            return "Please provide a number, such as 4 or 7th."

        number = int(match.group())

        if field == "year" and not 1 <= number <= 10:
            return "Year of study must be between 1 and 10."

        if field == "semester" and not 1 <= number <= 20:
            return "Semester must be between 1 and 20."

        saved_value = number

    ensure_profile_table()

    # Only update columns from the fixed allowlist above.
    with sqlite3.connect(DB_PATH) as connection:
        cursor = connection.execute(
            f"""
            UPDATE student_profile
            SET {column} = ?, updated_at = CURRENT_TIMESTAMP
            WHERE student_id = ?
            """,
            (saved_value, ACTIVE_STUDENT_ID),
        )

        if cursor.rowcount != 1:
            return "The profile was not saved. Please check the active student ID."

        connection.commit()

        # Read the value back to verify that SQLite saved it.
        row = connection.execute(
            f"""
            SELECT {column}
            FROM student_profile
            WHERE student_id = ?
            """,
            (ACTIVE_STUDENT_ID,),
        ).fetchone()

    if row is None or str(row[0]) != str(saved_value):
        return "I couldn't verify the saved value. Please try again."

    labels = {
        "name": "Name",
        "dob": "Date of birth",
        "email": "Email",
        "contact": "Contact number",
        "institution": "Institution",
        "year": "Year of study",
        "semester": "Current semester",
    }

    return f"{labels[field]} saved successfully: {saved_value}"


def update_profile_contact(field, value):
    """Keep compatibility with existing email/contact update calls."""
    return update_profile_field(field, value)


def handle_profile_update_request(prompt):
    """Handle explicit profile updates before sending a prompt to Ollama."""
    text = prompt.strip()
    lower = text.lower()

    # Only intercept explicit profile-update requests.
    if not re.search(
        r"\b(set|update|change|edit|correct|save|make)\b",
        lower,
    ):
        return None

    patterns = [
        (
            "dob",
            r"\b(?:date of birth|dob|birth date)\b"
            r"\s*(?:(?:as|to|is|=)\s*)?(.+?)\s*$",
        ),
        (
            "email",
            r"\b(?:email address|e-mail|email)\b"
            r"\s*(?:(?:as|to|is|=)\s*)?(.+?)\s*$",
        ),
        (
            "contact",
            r"\b(?:contact number|phone number|mobile number|contact|phone|mobile)\b"
            r"\s*(?:(?:as|to|is|=)\s*)?(.+?)\s*$",
        ),
        (
            "institution",
            r"\b(?:school|college|institution|university)\b"
            r"\s*(?:(?:name|as|to|is|=)\s*)?(.+?)\s*$",
        ),
        (
            "semester",
            r"\b(?:current semester|semester)\b"
            r"\s*(?:(?:as|to|is|=)\s*)?(.+?)\s*$",
        ),
        (
            "year",
            r"\b(?:year of study|current year|study year)\b"
            r"\s*(?:(?:as|to|is|=)\s*)?(.+?)\s*$",
        ),
        (
            "name",
            r"\b(?:profile name|full name|my name|name)\b"
            r"\s*(?:(?:as|to|is|=)\s*)?(.+?)\s*$",
        ),
    ]

    for field, pattern in patterns:
        match = re.search(pattern, text, re.IGNORECASE)

        if match:
            value = match.group(1).strip().strip("\"'.,!?")

            # Remove common command wording accidentally captured as a value.
            value = re.sub(
                r"^(?:as|to|is|=)\s*",
                "",
                value,
                flags=re.IGNORECASE,
            ).strip()

            if not value:
                return f"Please provide the new value for {field}."

            return update_profile_field(field, value)

    return None



# -------------------- Semester-wise Academic Storage --------------------

GRADE_POINTS = {
    "A+": 10.0,
    "A": 9.0,
    "B": 8.0,
    "C": 6.0,
    "D": 5.0,
    "P": 4.0,
    "F": 0.0,  # Fail; counted as zero grade points in GPA calculations.
}


def ensure_semester_academic_tables():
    """Create additional semester records without altering existing MCP tables."""
    with sqlite3.connect(DB_PATH) as connection:
        connection.execute("""
            CREATE TABLE IF NOT EXISTS semester_subject_grades (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                student_id INTEGER NOT NULL,
                semester INTEGER NOT NULL,
                subject_name TEXT NOT NULL,
                subject_code TEXT DEFAULT '',
                credits REAL NOT NULL DEFAULT 1,
                grade TEXT NOT NULL,
                grade_point REAL NOT NULL,
                updated_at TEXT DEFAULT CURRENT_TIMESTAMP,
                UNIQUE(student_id, semester, subject_name)
            )
        """)
        connection.execute("""
            CREATE TABLE IF NOT EXISTS semester_marksheets (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                student_id INTEGER NOT NULL,
                semester INTEGER NOT NULL,
                file_name TEXT NOT NULL,
                file_path TEXT NOT NULL,
                uploaded_at TEXT DEFAULT CURRENT_TIMESTAMP
            )
        """)
        connection.commit()


def get_semester_grade_rows():
    ensure_semester_academic_tables()
    with sqlite3.connect(DB_PATH) as connection:
        connection.row_factory = sqlite3.Row
        rows = connection.execute(
            "SELECT * FROM semester_subject_grades WHERE student_id = ? ORDER BY semester, subject_name",
            (ACTIVE_STUDENT_ID,),
        ).fetchall()
        return [dict(row) for row in rows]


def get_marksheet_rows():
    ensure_semester_academic_tables()
    with sqlite3.connect(DB_PATH) as connection:
        connection.row_factory = sqlite3.Row
        rows = connection.execute(
            "SELECT * FROM semester_marksheets WHERE student_id = ? ORDER BY semester DESC, uploaded_at DESC",
            (ACTIVE_STUDENT_ID,),
        ).fetchall()
        return [dict(row) for row in rows]


def semester_gpa(rows):
    credits = sum(float(row.get("credits") or 0) for row in rows)
    if credits <= 0:
        return None
    return sum(float(row.get("credits") or 0) * float(row.get("grade_point") or 0) for row in rows) / credits


# -------------------- Semester timetable and attendance helpers --------------------

def ensure_timetable_tables():
    """Keep timetable history separate from existing MCP attendance tables."""
    with sqlite3.connect(DB_PATH) as connection:
        connection.execute("""
            CREATE TABLE IF NOT EXISTS semester_timetable (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                student_id INTEGER NOT NULL,
                academic_year TEXT NOT NULL,
                semester INTEGER NOT NULL,
                subject_id INTEGER NOT NULL,
                subject_name TEXT NOT NULL,
                weekday INTEGER NOT NULL,
                start_time TEXT NOT NULL,
                end_time TEXT NOT NULL,
                room TEXT DEFAULT '',
                active INTEGER NOT NULL DEFAULT 1,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                UNIQUE(student_id, academic_year, semester, subject_id, weekday, start_time)
            )
        """)
        connection.execute("""
            CREATE TABLE IF NOT EXISTS semester_timetable_status (
                student_id INTEGER NOT NULL,
                semester INTEGER NOT NULL,
                confirmed INTEGER NOT NULL DEFAULT 0,
                asked_at TEXT,
                PRIMARY KEY(student_id, semester)
            )
        """)
        connection.commit()


def get_timetable_rows(semester=None, active_only=False):
    ensure_timetable_tables()
    query = "SELECT * FROM semester_timetable WHERE student_id = ?"
    params = [ACTIVE_STUDENT_ID]
    if semester is not None:
        query += " AND semester = ?"
        params.append(int(semester))
    if active_only:
        query += " AND active = 1"
    query += " ORDER BY weekday, start_time, subject_name"
    with sqlite3.connect(DB_PATH) as connection:
        connection.row_factory = sqlite3.Row
        return [dict(r) for r in connection.execute(query, params).fetchall()]


def find_timetable_class(subject_phrase, class_date):
    """Match an explicitly named subject to a timetable class on the given date."""
    profile = get_profile()
    semester = int(profile.get("current_semester") or 1)
    weekday = dt_date.fromisoformat(class_date).weekday()
    rows = get_timetable_rows(semester=semester, active_only=True)
    phrase = re.sub(r"[^a-z0-9 ]", " ", subject_phrase.lower()).strip()
    matches = []
    for row in rows:
        name = re.sub(r"[^a-z0-9 ]", " ", row["subject_name"].lower()).strip()
        if row["weekday"] == weekday and (phrase in name or name in phrase):
            matches.append(row)
    return matches


def save_attendance_via_mcp(subject_id, class_date, status):
    return call_tool_sync("mark_attendance", {
        "student_id": ACTIVE_STUDENT_ID,
        "subject_id": int(subject_id),
        "attendance_date": class_date,
        "status": status,
    })


def detect_timetable_attendance_request(processing_prompt):
    """Handle clear natural-language attendance commands using the saved timetable."""
    text = prompt.lower().strip()
    action_match = re.search(r"\b(present|attended|absent|missed)\b", text)
    attendance_words = any(x in text for x in ("attendance", "mark me", "mark attendance", "i was present", "i was absent", "attended", "missed class"))
    if not action_match or not attendance_words:
        return None
    status = "Absent" if action_match.group(1) in ("absent", "missed") else "Present"
    date_match = re.search(r"\b(today|yesterday|\d{4}-\d{2}-\d{2})\b", text)
    if date_match:
        token = date_match.group(1)
        class_date = (dt_date.today() if token == "today" else dt_date.today()-timedelta(days=1) if token == "yesterday" else dt_date.fromisoformat(token)).isoformat()
    else:
        class_date = dt_date.today().isoformat()
    # Remove command words/date so the remaining text can be matched to a subject name.
    text_for_subject = text.replace("today's", "today").replace("yesterday's", "yesterday")
    subject_phrase = re.sub(r"\b(mark|me|as|present|absent|attendance|attended|missed|class|for|the|today|yesterday|i|was|on|my|please|record)\b", " ", text_for_subject)
    subject_phrase = re.sub(r"\b\d{4}-\d{2}-\d{2}\b", " ", subject_phrase)
    subject_phrase = re.sub(r"\s+", " ", subject_phrase).strip(" .,!?")
    if not subject_phrase:
        return {"question": "Which subject should I record? Example: 'Mark me present for today's AI class.'"}
    try:
        matches = find_timetable_class(subject_phrase, class_date)
    except ValueError:
        return {"question": "Please use a valid date in YYYY-MM-DD format."}
    if len(matches) == 0:
        return {"question": f"I couldn't match '{subject_phrase}' to a class in your saved timetable for {class_date}. Please tell me the timetable details in AI Chat, for example: “Add AI to my timetable every Monday from 09:00 to 10:00, semester 5, subject ID 18.”"}
    if len(matches) > 1:
        choices = ", ".join(f"{m['subject_name']} at {m['start_time']} (subject ID {m['subject_id']})" for m in matches)
        return {"question": f"I found more than one matching class: {choices}. Please specify the class time."}
    row = matches[0]
    return {"attendance_action": {"subject_id": row["subject_id"], "subject_name": row["subject_name"], "date": class_date, "status": status}}


def handle_chat_only_updates(prompt):
    """Handle profile, grade and timetable changes only from AI Chat."""
    text = prompt.strip()
    lower = text.lower()

    # Profile field updates. Example: Update my college to ABC University.
    profile_patterns = [
        ("full_name", r"(?:update|change|set)\s+(?:my\s+)?(?:full name|name)\s+(?:to\s+)?(.+)$"),
        ("institution", r"(?:update|change|set)\s+(?:my\s+)?(?:college|school|institution)\s+(?:to\s+)?(.+)$"),
        ("date_of_birth", r"(?:update|change|set)\s+(?:my\s+)?(?:date of birth|dob)\s+(?:to\s+)?(\d{4}-\d{2}-\d{2})$"),
        ("current_year", r"(?:update|change|set)\s+(?:my\s+)?(?:current )?year(?: of study)?\s+(?:to\s+)?(\d{1,2})$"),
        ("current_semester", r"(?:update|change|set)\s+(?:my\s+)?(?:current )?semester\s+(?:to\s+)?(\d{1,2})$"),
        ("semester_start_date", r"(?:update|change|set)\s+(?:my\s+)?semester start date\s+(?:to\s+)?(\d{4}-\d{2}-\d{2})$"),
    ]
    for column, pattern in profile_patterns:
        match = re.search(pattern, text, re.IGNORECASE)
        if match:
            value = match.group(1).strip()
            try:
                if column in ("date_of_birth", "semester_start_date"):
                    parsed = dt_date.fromisoformat(value)
                    if column == "date_of_birth" and parsed > dt_date.today():
                        return "Date of birth cannot be in the future. Please send a valid date in YYYY-MM-DD format."
                    value = parsed.isoformat()
                elif column in ("current_year", "current_semester"):
                    value = int(value)
                    if value < 1 or value > (12 if column == "current_year" else 24):
                        return "Please provide a valid year (1–12) or semester (1–24)."
                ensure_profile_table()
                with sqlite3.connect(DB_PATH) as connection:
                    connection.execute(f"UPDATE student_profile SET {column} = ?, updated_at = CURRENT_TIMESTAMP WHERE student_id = ?", (value, ACTIVE_STUDENT_ID))
                    connection.commit()
                return f"Updated your profile: **{column.replace('_', ' ').title()}** = **{value}**."
            except ValueError:
                return "Please use a valid date in YYYY-MM-DD format or a valid number."

    # Subject CGPA query. This calculates a credit-weighted grade point for one subject
    # across all semesters where that subject has a saved grade.
    asks_subject_cgpa = (
        any(term in lower for term in ("cgpa", "sgpa", "grade point", "grade points"))
        and any(term in lower for term in ("subject", "in ", "for ", "of "))
        and not any(term in lower for term in ("add", "save", "set", "update", "record", "enter"))
    )
    if asks_subject_cgpa:
        subject_query = text
        subject_query = re.sub(
            r"^(?:please\s+)?(?:tell me|show me|check|calculate|what is|what's|find|get|show|calculate)\s+",
            "", subject_query, flags=re.IGNORECASE
        ).strip()
        subject_query = re.sub(
            r"^(?:my\s+)?(?:subject\s+)?(?:cgpa|sgpa|grade points?|grade point)\s+(?:for|of|in)\s+",
            "", subject_query, flags=re.IGNORECASE
        ).strip()
        subject_query = re.sub(
            r"^(?:my\s+)?(?:cgpa|sgpa)\s+(?:for|of|in)\s+",
            "", subject_query, flags=re.IGNORECASE
        ).strip()
        subject_query = re.sub(
            r"^(?:my\s+)?(?:subject\s+)?(?:cgpa|sgpa)\s+(?:in|for|of)\s+",
            "", subject_query, flags=re.IGNORECASE
        ).strip()
        subject_query = re.sub(
            r"^(?:what is|what's|check|calculate|show|get|find)\s+(?:my\s+)?(?:subject\s+)?(?:cgpa|sgpa)\s+(?:in|for|of)\s+",
            "", subject_query, flags=re.IGNORECASE
        ).strip()
        subject_query = re.sub(
            r"^(?:my\s+)?(?:cgpa|sgpa)\s+(?:in|for|of)\s+",
            "", subject_query, flags=re.IGNORECASE
        ).strip()
        subject_query = re.sub(
            r"\s+(?:subject\s+)?(?:cgpa|sgpa|grade points?|grade point)(?:\s+please)?[?.!]*$",
            "", subject_query, flags=re.IGNORECASE
        ).strip(" ?!.,:")
        subject_query = re.sub(r"^(?:subject\s+)", "", subject_query, flags=re.IGNORECASE).strip()

        # Common natural-language forms: "What is my CGPA in Generative AI?"
        match = re.search(
            r"(?:cgpa|sgpa|grade points?|grade point)\s+(?:for|of|in)\s+(.+?)[?.!]*$",
            text, re.IGNORECASE
        )
        if match:
            subject_query = match.group(1).strip(" ?!.,:")
        else:
            match = re.search(
                r"(?:in|for|of)\s+(.+?)\s+(?:subject\s+)?(?:cgpa|sgpa|grade points?|grade point)[?.!]*$",
                text, re.IGNORECASE
            )
            if match:
                subject_query = match.group(1).strip(" ?!.,:")

        if not subject_query or subject_query.lower() in {"my", "the subject", "subject", "all subjects"}:
            return "Which subject do you want to check? For example: **What is my CGPA in Generative AI?**"

        ensure_semester_academic_tables()
        with sqlite3.connect(DB_PATH) as connection:
            connection.row_factory = sqlite3.Row
            rows = connection.execute(
                """SELECT semester, subject_name, credits, grade, grade_point
                   FROM semester_subject_grades
                   WHERE student_id = ? AND lower(subject_name) = lower(?)
                   ORDER BY semester""",
                (ACTIVE_STUDENT_ID, subject_query),
            ).fetchall()
            if not rows:
                # If the exact phrase does not match, offer close subject names rather than guessing.
                all_rows = connection.execute(
                    """SELECT DISTINCT subject_name FROM semester_subject_grades
                       WHERE student_id = ? ORDER BY subject_name""",
                    (ACTIVE_STUDENT_ID,),
                ).fetchall()
                available = [row["subject_name"] for row in all_rows]
                similar = [name for name in available if subject_query.lower() in name.lower() or name.lower() in subject_query.lower()]
                if similar:
                    return "I couldn't find an exact match for **" + subject_query + "**. Did you mean: " + ", ".join(f"**{name}**" for name in similar[:5]) + "?"
                if available:
                    return "I couldn't find a saved grade for **" + subject_query + "**. Subjects with saved grades: " + ", ".join(f"**{name}**" for name in available) + "."
                return "You don't have any subject grades saved yet. Add a subject grade with its semester and credits first."

        total_credits = sum(float(row["credits"] or 0) for row in rows)
        if total_credits <= 0:
            return f"Saved records for **{subject_query}** don't have valid credits, so I can't calculate its CGPA."
        weighted_points = sum(float(row["credits"] or 0) * float(row["grade_point"] or 0) for row in rows)
        subject_cgpa = weighted_points / total_credits
        details = "\n".join(
            f"- Semester **{row['semester']}**: grade **{row['grade']}**, grade points **{float(row['grade_point']):g}**, credits **{float(row['credits']):g}**"
            for row in rows
        )
        return (
            f"Your credit-weighted CGPA for **{rows[0]['subject_name']}** across {len(rows)} saved semester record(s) is **{subject_cgpa:.2f}/10**.\n\n"
            f"**Calculation:** total weighted grade points ÷ total credits = {weighted_points:.2f} ÷ {total_credits:g} = **{subject_cgpa:.2f}**.\n\n"
            f"**Records used:**\n{details}"
        )

    # Subject grade update. Example: In semester 4, set Machine Learning grade A with 4 credits.
    grade_intent = any(word in lower for word in ("grade", "sgpa", "cgpa", "subject result")) and any(word in lower for word in ("add", "save", "set", "update", "record", "enter"))
    if grade_intent:
        sem_match = re.search(r"\bsemester\s*(\d{1,2})\b", lower)
        grade_match = re.search(r"\bgrade\s*(?:to|is|=|:)?\s*(A\+|A|B|C|D|P|F)(?=\s|[,.;!?]|$)", text, re.IGNORECASE)
        credit_match = re.search(r"\b(\d+(?:\.\d+)?)\s*credits?\b", lower)
        # Support forms like "Machine Learning grade A, semester 4, 4 credits".
        if sem_match and grade_match:
            subject_match = re.search(
                  r"(?:for|subject|add|record|save|update|enter|set)\s+(.+?)\s+(?:grade|with grade)\b",
                   text,
                   re.IGNORECASE,
                   )
            if not subject_match:
               subject_match = re.search(
                    r"^(.+?)\s+grade\s*(?:to|is|=|:)?\s*(?:A\+|A|B|C|D|P|F)\b",
                    text,
                    re.IGNORECASE,
                )
            subject_name = subject_match.group(1).strip(" ,.-") if subject_match else ""
            subject_name = re.sub(
               r"^(?:(?:in\s+)?semester\s+\d{1,2}\s*,?\s*)?"
               r"(?:(?:please\s+)?(?:set|add|record|save|update|enter)\s+)+",
             "",
              subject_name,
              flags=re.IGNORECASE,
            ).strip(" ,.-")

            subject_name = re.sub(
                 r"\s+subject$",
                 "",
                 subject_name,
                 flags=re.IGNORECASE,
                ).strip(" ,.-")
            if not subject_name or subject_name.lower() in {"my", "the subject", "subject"}:
                return "Please include the subject name. Example: ‘In semester 4, set Machine Learning grade A with 4 credits.’"
            semester = int(sem_match.group(1))
            grade = grade_match.group(1).upper()
            ensure_semester_academic_tables()
            with sqlite3.connect(DB_PATH) as connection:
                existing = connection.execute(
                    "SELECT credits FROM semester_subject_grades WHERE student_id = ? AND semester = ? AND lower(subject_name) = lower(?) LIMIT 1",
                    (ACTIVE_STUDENT_ID, semester, subject_name),
                ).fetchone()
                if credit_match:
                    credits = float(credit_match.group(1))
                elif existing:
                    # A grade-only correction must not overwrite the subject's stored credits.
                    credits = float(existing[0])
                else:
                    return (
                        f"I can save grade **{grade}** for **{subject_name}** in semester **{semester}**, "
                        "but I need the subject's credit value first. Please send the number of credits. "
                        "I won't assume a default."
                    )
                if credits <= 0 or credits > 20:
                    return "Credits must be greater than 0 and no more than 20."
                connection.execute(
                    """INSERT INTO semester_subject_grades (student_id, semester, subject_name, subject_code, credits, grade, grade_point, updated_at)
                    VALUES (?, ?, ?, '', ?, ?, ?, CURRENT_TIMESTAMP)
                    ON CONFLICT(student_id, semester, subject_name) DO UPDATE SET
                    credits=excluded.credits, grade=excluded.grade, grade_point=excluded.grade_point, updated_at=CURRENT_TIMESTAMP""",
                    (ACTIVE_STUDENT_ID, semester, subject_name, credits, grade, GRADE_POINTS[grade]),
                )
                connection.commit()
            return f"Saved **{subject_name}** for semester **{semester}**: grade **{grade}**, credits **{credits:g}**, grade points **{GRADE_POINTS[grade]:g}**."
        return "To update grades, say: ‘In semester 4, set Machine Learning grade A with 4 credits.’ Include the semester, subject name, grade (A+, A, B, C, D, P, or F), and optionally credits."

    # Timetable creation/update. Example: Add AI to timetable every Monday 09:00 to 10:00 semester 5 subject ID 18.
    timetable_intent = any(word in lower for word in ("timetable", "class schedule")) and any(word in lower for word in ("add", "save", "update", "change", "schedule")) and not any(word in lower for word in ("show", "view", "what is", "display"))
    if timetable_intent:
        day_match = re.search(r"\b(monday|tuesday|wednesday|thursday|friday|saturday|sunday)\b", lower)
        time_match = re.search(r"\b([01]\d|2[0-3]):([0-5]\d)\s*(?:to|-)\s*([01]\d|2[0-3]):([0-5]\d)\b", lower)
        sem_match = re.search(r"\bsemester\s*(\d{1,2})\b", lower)
        sid_match = re.search(r"\bsubject\s*id\s*(\d+)\b", lower)
        subject_match = re.search(r"(?:add|save|schedule|update)\s+(.+?)\s+(?:to my timetable|in my timetable|on|every)\b", text, re.IGNORECASE)
        if not all((day_match, time_match, sem_match, sid_match, subject_match)):
            return "To update your timetable in chat, include subject name, weekday, start/end times, semester, and existing subject ID. Example: ‘Add Artificial Intelligence to my timetable every Monday 09:00 to 10:00, semester 5, subject ID 18.’"
        subject_name = subject_match.group(1).strip(" ,.-")
        start_time = f"{time_match.group(1)}:{time_match.group(2)}"
        end_time = f"{time_match.group(3)}:{time_match.group(4)}"
        if end_time <= start_time:
            return "The class end time must be later than its start time on the same day."
        semester = int(sem_match.group(1))
        weekday = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"].index(day_match.group(1))
        ensure_timetable_tables()
        with sqlite3.connect(DB_PATH) as connection:
            connection.execute("""INSERT INTO semester_timetable (student_id, academic_year, semester, subject_id, subject_name, weekday, start_time, end_time, room, active) VALUES (?, ?, ?, ?, ?, ?, ?, ?, '', 1) ON CONFLICT(student_id, academic_year, semester, subject_id, weekday, start_time) DO UPDATE SET subject_name=excluded.subject_name, end_time=excluded.end_time, active=1""", (ACTIVE_STUDENT_ID, str(dt_date.today().year), semester, int(sid_match.group(1)), subject_name, weekday, start_time, end_time))
            connection.commit()
        return f"Saved timetable class: **{subject_name}**, **{day_match.group(1).title()} {start_time}–{end_time}**, semester **{semester}**, subject ID **{sid_match.group(1)}**."

    if any(phrase in lower for phrase in ("update timetable", "new semester timetable", "semester ended")):
        return "Tell me the new semester number and each class in this format: ‘Add Database Systems to my timetable every Tuesday 11:00 to 12:00, semester 6, subject ID 19.’ I’ll save each class and preserve previous semester history."

    return None


# -------------------- Chat Interface --------------------

if "chat_history" not in st.session_state:
    st.session_state.chat_history = [
        {
            "role": "assistant",
            "content": (
                "Hi! I'm your Student AI Assistant. Ask me about your "
                "assignments, attendance, marks, or study notes. "
                "I'll retrieve your academic records through MCP when possible."
            ),
        }
    ]



def detect_academic_request(prompt):
    """Identify profile updates and academic requests that use real data."""

    profile_answer = handle_profile_update_request(prompt)
    if profile_answer is not None:
        return {"profile_answer": profile_answer}

    text = prompt.lower()

    student_match = re.search(
        r"\bstudent(?:\s+id)?\s*[:#]?\s*(\d+)\b", text
    )
    subject_match = re.search(
        r"\bsubject(?:\s+id)?\s*[:#]?\s*(\d+)\b", text
    )

    # This is a single-user assistant: always use the active local profile.
    # Do not require or accept a student ID in the user's message.
    student_id = ACTIVE_STUDENT_ID
    subject_id = int(subject_match.group(1)) if subject_match else None
    
    # Study schedule: create a session
    if any(word in text for word in [
        "schedule", "study session", "study plan", "revision session"
    ]) and not any(word in text for word in [
        "show", "view", "get", "list", "mark", "complete", "finish"
    ]):
        if student_id is None:
            return {
                "question": (
                    "Please provide the requested details. Example: "
                    "'Schedule AI revision tomorrow "
                    "at 6 PM for 45 minutes.'"
                )
            }

        date_match = re.search(
            r"\b(\d{4}-\d{2}-\d{2}|today|tomorrow)\b",
            text,
        )

        if not date_match:
            return {
                "question": (
                    "Please specify today, tomorrow, or a date "
                    "in YYYY-MM-DD format."
                )
            }

        requested_date = date_match.group(1)

        if requested_date == "today":
            study_date = dt_date.today().isoformat()
        elif requested_date == "tomorrow":
            study_date = (
                dt_date.today() + timedelta(days=1)
            ).isoformat()
        else:
            try:
                study_date = dt_date.fromisoformat(
                    requested_date
                ).isoformat()
            except ValueError:
                return {
                    "question": "Please provide a valid study date."
                }
        time_match = re.search(
            r"\b(?:at\s*)?(\d{1,2})(?::(\d{2}))?\s*(am|pm)\b",
            text,
        )

        start_time = ""
        if time_match:
            hour = int(time_match.group(1))
            minute = int(time_match.group(2) or 0)
            meridiem = time_match.group(3)

            if not (1 <= hour <= 12 and 0 <= minute <= 59):
                return {"question": "Please provide a valid time, such as 6 PM."}

            hour = hour % 12
            if meridiem == "pm":
                hour += 12

            start_time = f"{hour:02d}:{minute:02d}"

        duration_match = re.search(
            r"\b(\d+)\s*(?:minutes?|mins?)\b",
            text,
        )
        duration = int(duration_match.group(1)) if duration_match else 60

        if duration <= 0:
            return {"question": "Study duration must be greater than zero."}

        title = prompt
        title = re.sub(
            r"\b(?:for\s+student\s+)\d+\b", "", title,
            flags=re.IGNORECASE,
        )
        title = re.sub(
            r"\b(?:schedule|plan|add|create|a|study|session)\b",
            "", title, flags=re.IGNORECASE,
        )
        title = re.sub(
            r"\b(?:today|tomorrow|\d{4}-\d{2}-\d{2})\b",
            "", title, flags=re.IGNORECASE,
        )
        title = re.sub(
            r"\b(?:at\s*)?\d{1,2}(?::\d{2})?\s*(?:am|pm)\b",
            "", title, flags=re.IGNORECASE,
        )
        title = re.sub(
            r"\bfor\s+\d+\s*(?:minutes?|mins?)\b",
            "", title, flags=re.IGNORECASE,
        )
        title = re.sub(r"\s+", " ", title).strip(" ,.!?")

        if not title:
            return {"question": "Please provide a study session title."}

        return {
            "tool": "schedule_study_session",
            "arguments": {
                "student_id": student_id,
                "title": title,
                "study_date": study_date,
                "start_time": start_time,
                "duration_minutes": duration,
            },
            "description": "study schedule",
        }

    # View study schedule
    if any(phrase in text for phrase in [
        "study schedule", "study sessions", "today's schedule",
        "todays schedule", "upcoming study"
    ]) or (
        "show" in text and "schedule" in text and "study" in text
    ):
        if student_id is None:
            return {
                "question": (
                    "Example: "
                    "'Show my study schedule today.'"
                )
            }

        date_match = re.search(
            r"\b(\d{4}-\d{2}-\d{2}|today|tomorrow)\b",
            text,
        )

        study_date = ""
        if date_match:
            requested_date = date_match.group(1)

            if requested_date == "today":
                study_date = dt_date.today().isoformat()
            elif requested_date == "tomorrow":
                study_date = (
                    dt_date.today() + timedelta(days=1)
                ).isoformat()
            else:
                try:
                    study_date = dt_date.fromisoformat(
                        requested_date
                    ).isoformat()
                except ValueError:
                    return {
                        "question": "Please provide a valid date."
                    }

        return {
            "tool": "get_study_schedule_tool",
            "arguments": {
                "student_id": student_id,
                "study_date": study_date,
            },
            "description": "study schedule",
        }

    # Update a study session's status
    if any(phrase in text for phrase in [
        "mark study session", "complete study session",
        "finish study session", "skip study session"
    ]):
        session_match = re.search(
            r"\bstudy\s+session\s+#?(\d+)\b", text
        )

        if not session_match:
            return {
                "question": (
                    "Please include the session ID, such as "
                    "'Mark study session 3 as completed.'"
                )
            }

        session_id = int(session_match.group(1))

        if "skip" in text:
            status = "Skipped"
        elif any(word in text for word in ["complete", "completed", "finish", "finished"]):
            status = "Completed"
        else:
            status = "Planned"

        return {
            "tool": "update_study_session",
            "arguments": {
                "session_id": session_id,
                "status": status,
            },
            "description": "study session status",
        }

    # Create an assignment
    create_words = [
        "add assignment",
        "create assignment",
        "add an assignment",
        "create an assignment",
        "assign an assignment",
    ]

    if any(phrase in text for phrase in create_words):
        if student_id is None:
            return {
                "question": "Example: "
                            "'Add an assignment titled MCP Project "
                            "with deadline 2026-10-30.'"
            }

        title_match = re.search(
            r"\btitle(?:d)?\s*(?:is|as|:)?\s+(.+?)"
            r"\s+\bwith\s+(?:the\s+)?deadline\b",
            prompt,
            re.IGNORECASE,
        )

        if not title_match:
            title_match = re.search(
                r"\bassignment\s+(?:for\s+student\s+\d+\s+)?"
                r"(?:called|named)\s+(.+?)"
                r"\s+\b(?:with\s+)?deadline\b",
                prompt,
                re.IGNORECASE,
            )

        deadline_match = re.search(
            r"\bdeadline\s*(?:is|on|:)?\s*(\d{4}-\d{2}-\d{2})\b",
            text,
        )

        if not title_match or not deadline_match:
            return {
                "question": "Please provide the assignment title and deadline "
                            "in YYYY-MM-DD format. Example: "
                            "'Add an assignment titled MCP Project "
                            "with deadline 2026-10-30.'"
            }

        title = title_match.group(1).strip(" '\".!?")
        deadline = deadline_match.group(1)

        try:
            dt_date.fromisoformat(deadline)
        except ValueError:
            return {
                "question": "That deadline is invalid. Please use a valid "
                            "date in YYYY-MM-DD format."
            }

        return {
            "tool": "create_assignment",
            "arguments": {
                "student_id": student_id,
                "title": title,
                "deadline": deadline,
            },
            "description": "create assignment",
        }

    # Notes
    if any(word in text for word in ["note", "notes", "study material"]):
        
    # Save a note
     if re.search(r"\b(save|add|create)\s+(?:a\s+)?notes?\b", text):
        if student_id is None:
            return {
                "question": "Example: "
                            "'Save a note titled Python Revision "
                            "with content Python supports lists.'"
            }

        title_match = re.search(
            r"\btitle(?:d)?\s*(?:is|as|:)?\s*(.+?)"
            r"\s+\bwith\s+content\b",
            prompt,
            re.IGNORECASE,
        )

        content_match = re.search(
            r"\bwith\s+content\s*[:=]?\s*(.+)$",
            prompt,
            re.IGNORECASE,
        )

        if not title_match or not content_match:
            return {
                "question": "Please provide both a note title and its content. "
                            "Example: 'Save a note titled Python Revision "
                            "with content Python supports lists.'"
            }

        title = title_match.group(1).strip(" '\".!?")
        content = content_match.group(1).strip(" '\".!?")

        return {
            "tool": "save_note",
            "arguments": {
                "student_id": student_id,
                "title": title,
                "content": content,
            },
            "description": "save study note",
        }

    # Search notes
    if any(word in text for word in ["note", "notes", "study material"]):
        keyword_match = re.search(
            r"\b(?:about|on|containing|for)\s+(.+?)(?:\s+for student\b|$)",
            text,
        )
        keyword = (
            keyword_match.group(1).strip(" ?.!") if keyword_match else ""
        )

        if not keyword:
            keyword = re.sub(
                r"\b(find|search|show|get|my|me|the|note|notes|"
                r"study|material|materials|student|id|for|about|on)\b",
                "",
                text,
            ).strip(" ?.!")

        if student_id is None:
            return {
                "question": "Example: "
                            "'Find my notes about MCP.'"
            }

        if not keyword:
            return {
                "question": "What topic should I search for in your notes?"
            }

        return {
            "tool": "find_notes",
            "arguments": {
                "student_id": student_id,
                "keyword": keyword,
            },
            "description": "study notes",
        }


    # Upcoming assignments and deadlines
    if any(word in text for word in [
        "assignment", "assignments", "deadline", "deadlines", "due soon"
    ]):
        if student_id is None:
            return {
                "question": "Example: "
                            "'Show my upcoming assignments.'"
            }

        return {
            "tool": "list_upcoming_assignments",
            "arguments": {"student_id": student_id},
            "description": "upcoming assignments and deadlines",
        }

    # Attendance
    if any(word in text for word in [
        "attendance", "attended classes", "classes attended"
    ]):
        if student_id is None or subject_id is None:
            return {
                "question": "Please choose a subject, for example: "
                            "'Check attendance for subject 18.'"
            }

        return {
            "tool": "check_attendance",
            "arguments": {
                "student_id": student_id,
                "subject_id": subject_id,
            },
            "description": "attendance records",
        }

    # Average marks percentage
    if any(word in text for word in [
        "average percentage", "average marks", "overall percentage",
        "marks percentage", "calculate percentage"
    ]):
        if student_id is None:
            return {
                "question": "Example: "
                            "'Calculate my average percentage.'"
            }

        return {
            "tool": "calculate_average_percentage",
            "arguments": {"student_id": student_id},
            "description": "average marks percentage",
        }

    # Marks
    if any(word in text for word in ["marks", "scores", "my results"]):
        if student_id is None:
            return {
                "question": "Example: "
                            "'Show my marks.'"
            }

        return {
            "tool": "view_marks",
            "arguments": {"student_id": student_id},
            "description": "marks records",
        }

    return None



if st.session_state.current_page == "AI Chat":
    for message in st.session_state.chat_history:
        with st.chat_message(message["role"]):
            st.markdown(message["content"])


    if prompt := st.chat_input("Ask me to update your profile, grades, timetable, attendance, assignments, or study notes..."):
        processing_prompt = prompt
        # Resolve short grade-correction follow-ups from the previous full grade request.
        followup_grade = re.search(
            r"\bgrade\s*(?:is|to|=|:)?\s*(A\+|A|B|C|D|P|F)(?=\s|[,.;!?]|$).*\b(?:update|change|correct|fix)\b|\b(?:update|change|correct|fix)\b.*\bgrade\s*(?:is|to|=|:)?\s*(A\+|A|B|C|D|P|F)(?=\s|[,.;!?]|$)",
            prompt, re.IGNORECASE
        )
        if followup_grade:
            new_grade = (followup_grade.group(1) or followup_grade.group(2)).upper()
            for previous_message in reversed(st.session_state.chat_history):
                if previous_message.get("role") != "user":
                    continue
                previous_prompt = previous_message.get("content", "")
                if re.search(r"\bsemester\s*\d+\b", previous_prompt, re.IGNORECASE) and re.search(r"\bgrade\b", previous_prompt, re.IGNORECASE):
                    processing_prompt, count = re.subn(
                        r"(\bgrade\s*(?:to|is|=|:)?\s*)(A\+|A|B|C|D|P|F)(?=\s|[,.;!?]|$)",
                        lambda match: match.group(1) + new_grade,
                        previous_prompt,
                        count=1,
                        flags=re.IGNORECASE,
                    )
                    if count:
                        break

        st.session_state.chat_history.append(
            {"role": "user", "content": prompt}
        )

        with st.chat_message("user"):
            st.markdown(prompt)

        with st.chat_message("assistant"):
            with st.spinner("Thinking..."):
                try:
                    
                    chat_update_answer = handle_chat_only_updates(processing_prompt)

                    # If it was not a grade/timetable/chat-only update,
                    # try the profile handler.
                    if chat_update_answer is None:
                      chat_update_answer = handle_profile_update_request(processing_prompt)

                    attendance_request = None if chat_update_answer is not None else detect_timetable_attendance_request(processing_prompt)
                    if chat_update_answer is not None:
                        answer = chat_update_answer
                    elif attendance_request and "attendance_action" in attendance_request:
                        action = attendance_request["attendance_action"]
                        result = save_attendance_via_mcp(action["subject_id"], action["date"], action["status"])
                        records = parse_tool_result(result)
                        if len(records) == 1 and isinstance(records[0], dict):
                            record = records[0]
                        elif isinstance(records, dict):
                            record = records
                        else:
                            record = {"result": str(result)}
                        if record.get("success", True) and not record.get("error"):
                            answer = f"Attendance request sent to the MCP server for **{action['subject_name']}** on **{action['date']}**: **{action['status']}**.\n\nServer result: {record}"
                        else:
                            answer = f"I couldn't confirm that attendance was saved. MCP result: {record}"
                    else:
                        request = detect_academic_request(processing_prompt)

                    if chat_update_answer is not None:
                        pass
                    elif attendance_request and "question" in attendance_request:
                        answer = attendance_request["question"]
                    elif attendance_request and "attendance_action" in attendance_request:
                        pass
                    elif request and "profile_answer" in request:
                        answer = request["profile_answer"]

                    elif request and "question" in request:
                        answer = request["question"]

                    elif request and "tool" in request:
                        result = call_tool_sync(
                            request["tool"],
                            request["arguments"],
                        )

                        st.caption(f"MCP tool used: {request['tool']}")
                        with st.expander("Debug: Actual MCP result"):
                            st.code(repr(result), language="python")

                    
                        if request["tool"] == "schedule_study_session":
                            records = parse_tool_result(result)
                            if isinstance(records, list) and len(records) == 1:
                                records = records[0]

                            if isinstance(records, dict) and records.get("success"):
                                answer = (
                                    "### Study session scheduled!\n\n"
                                    f"- **Title:** {records.get('title', request['arguments']['title'])}\n"
                                    f"- **Date:** {records.get('study_date', request['arguments']['study_date'])}\n"
                                    f"- **Time:** {records.get('start_time', 'Not specified')}\n"
                                    f"- **Duration:** {records.get('duration_minutes', request['arguments']['duration_minutes'])} minutes\n"
                                    f"- **Session ID:** {records.get('session_id', 'N/A')}"
                                )
                            else:
                                error = records.get("error", "Unknown error") if isinstance(records, dict) else str(records)
                                answer = f"Could not schedule the session: {error}"

                        elif request["tool"] == "get_study_schedule_tool":
                            records = parse_tool_result(result)
                            if isinstance(records, dict):
                                records = [records]

                            valid_sessions = [
                                item for item in records
                                if isinstance(item, dict) and "id" in item
                            ]

                            if valid_sessions:
                                answer = "### Your Study Schedule\n\n"
                                for session in valid_sessions:
                                    answer += (
                                        f"- **{session.get('title', 'Untitled')}**\n"
                                        f"  - Session ID: {session.get('id')}\n"
                                        f"  - Date: {session.get('study_date', 'N/A')}\n"
                                        f"  - Time: {session.get('start_time') or 'Not specified'}\n"
                                        f"  - Duration: {session.get('duration_minutes', 60)} minutes\n"
                                        f"  - Status: {session.get('status', 'Planned')}\n\n"
                                    )
                            else:
                                error = next(
                                    (item["error"] for item in records
                                     if isinstance(item, dict) and "error" in item),
                                    None,
                                )
                                answer = (
                                    f"Could not retrieve the schedule: {error}"
                                    if error
                                    else "No study sessions were found for the requested date."
                                )

                        elif request["tool"] == "update_study_session":
                            records = parse_tool_result(result)
                            if isinstance(records, list) and len(records) == 1:
                                records = records[0]

                            if isinstance(records, dict) and records.get("success"):
                                answer = (
                                    f"Study session **{records.get('session_id')}** "
                                    f"updated to **{records.get('status')}**."
                                )
                            else:
                                error = records.get("error", "Unknown error") if isinstance(records, dict) else str(records)
                                answer = f"Could not update the study session: {error}"

                        elif request["tool"] == "find_notes":

                            records = parse_tool_result(result)

                            valid_notes = [
                                note for note in records
                                if isinstance(note, dict)
                                and ("title" in note or "content" in note)
                                and "error" not in note
                            ]

                            if valid_notes:
                                answer_parts = []
                                for note in valid_notes:
                                    answer_parts.append(
                                        f"### {note.get('title', 'Untitled note')}\n\n"
                                        f"{note.get('content', 'No content available')}"
                                    )
                                answer = "\n\n".join(answer_parts)
                            else:
                                answer = "No matching notes were found in the database."
                    
                        elif request["tool"] == "list_upcoming_assignments":
                            records = parse_tool_result(result)

                            # Normalize the result into a list of assignments
                            if isinstance(records, dict):
                                if "error" in records:
                                    answer = f"Could not retrieve assignments: {records['error']}"
                                elif "title" in records or "id" in records:
                                    records = [records]
                                    answer = ""
                                else:
                                    records = []
                                    answer = "There are no upcoming assignments for this student."
                            elif isinstance(records, list):
                                answer = "You have no upcoming assignments." if not records else ""
                            else:
                                records = []
                                answer = "There are no upcoming assignments for this student."

                            if records:
                                answer = "### Upcoming Assignments\n\n"
                                for assignment in records:
                                    if isinstance(assignment, dict):
                                        answer += (
                                            f"- **{assignment.get('title', 'Untitled')}**\n"
                                            f"  - Deadline: {assignment.get('deadline', 'Not specified')}\n"
                                            f"  - Status: {assignment.get('status', 'Not specified')}\n\n"
                                        )
                    
                        elif request["tool"] == "check_attendance":
                            records = parse_tool_result(result)
                            if isinstance(records, list) and len(records) == 1:
                               records = records[0]
                            if isinstance(records, dict) and "error" in records:
                                answer = f"Could not check attendance: {records['error']}"

                            elif isinstance(records, dict):
                                total = records.get(
                                    "total_classes",
                                    records.get("total", 0)
                                )
                                attended = records.get(
                                    "attended_classes",
                                    records.get("attended", 0)
                                )
                                percentage = records.get("percentage")

                                if percentage is None:
                                    percentage = (
                                        attended / total * 100 if total else 0
                                    )

                                answer = (
                                    "### Attendance Report\n\n"
                                    f"- **Subject ID:** {request['arguments']['subject_id']}\n"
                                    f"- **Total classes:** {total}\n"
                                    f"- **Attended classes:** {attended}\n"
                                    f"- **Attendance:** {percentage:.2f}%"
                                )
                            else:
                                answer = (
                                    "The attendance tool returned an unexpected "
                                    f"result: {records}"
                                )
                    
                        elif request["tool"] == "view_marks":
                            records = parse_tool_result(result)

                            if isinstance(records, dict):
                                records = [records]

                            if isinstance(records, list):
                                valid_marks = [
                                    item for item in records
                                    if isinstance(item, dict)
                                    and "score" in item
                                    and "max_score" in item
                                ]

                                if valid_marks:
                                    answer = "### Marks Report\n\n"
                                    for item in valid_marks:
                                        answer += (
                                            f"- **Subject:** {item.get('subject', 'Unknown')}\n"
                                            f"- **Score:** {item['score']} / {item['max_score']}\n"
                                            f"- **Semester:** {item.get('semester', 'N/A')}\n\n"
                                        )
                                else:
                                    answer = "No marks records were found for this student."
                            else:
                                answer = f"Unexpected marks result: {records}"
                    
                        elif request["tool"] == "calculate_average_percentage":
                            records = parse_tool_result(result)

                            if isinstance(records, list) and len(records) == 1:
                                records = records[0]

                            if isinstance(records, dict) and "error" in records:
                                answer = (
                                    "Could not calculate average percentage: "
                                    f"{records['error']}"
                                )
                            elif isinstance(records, dict):
                                percentage = records.get("average_percentage")

                                if percentage is None:
                                    percentage = records.get("percentage")

                                if percentage is None:
                                    percentage = records.get("average")

                                if percentage is not None:
                                    answer = (
                                        "### Average Marks Percentage\n\n"
                                        f"**Average Percentage:** {float(percentage):.2f}%"
                                    )
                                else:
                                    answer = (
                                        "The tool returned data in an unexpected format:\n\n"
                                        f"{records}"
                                    )
                            else:
                                answer = f"Unexpected result: {records}"

                    
                        elif request["tool"] == "create_assignment":
                            if isinstance(result, dict) and result.get("success"):
                                answer = (
                                    "Assignment created successfully!\n\n"
                                    f"**Title:** {request['arguments']['title']}\n\n"
                                    f"**Deadline:** {request['arguments']['deadline']}\n\n"
                                    f"**Assignment ID:** {result.get('assignment_id', 'N/A')}"
                                )
                            else:
                                error = (
                                    result.get("error", "Unknown error")
                                    if isinstance(result, dict)
                                    else str(result)
                                )
                                answer = f"Could not create the assignment: {error}"
                    
                        elif request["tool"] == "save_note":
                            if isinstance(result, list) and len(result) == 1:
                                result = result[0]

                            if isinstance(result, dict) and result.get("success"):
                                answer = (
                                    "Study note saved successfully!\n\n"
                                    f"**Title:** {request['arguments']['title']}\n\n"
                                    f"**Note ID:** {result.get('note_id', 'Saved')}"
                                )
                            elif isinstance(result, dict) and "error" in result:
                                answer = f"Could not save note: {result['error']}"
                            else:
                                answer = f"Save note result: {result}"
 
                        else:
                            result_text = json.dumps(result, ensure_ascii=False, default=str)
                            response = ollama.chat(
                                model=MODEL,
                                messages=[
                                    {
                                        "role": "system",
                                        "content": (
                                            "Explain the supplied academic records clearly. "
                                            "Use only the actual tool result. Do not invent data. "
                                            "If the result is empty, say no matching records "
                                            "were found. Marks percentage is not the same as CGPA."
                                        ),
                                    },
                                    {
                                        "role": "user",
                                        "content": (
                                            f"User question: {prompt}\\n\\n"
                                            f"Actual MCP result for {request['description']}:\\n"
                                            f"{result_text}"
                                        ),
                                    },
                                ],
                            )
                            answer = response["message"]["content"]

                    else:
                        response = ollama.chat(
                            model=MODEL,
                            messages=[
                                {"role": "system", "content": SYSTEM_PROMPT},
                                *st.session_state.chat_history,
                            ],
                        )
                        answer = response["message"]["content"]

                    st.markdown(answer)
                    st.session_state.chat_history.append(
                        {"role": "assistant", "content": answer}
                    )

                except Exception as exc:
                    st.error("The request could not be completed.")
                    st.caption(str(exc))


if st.session_state.current_page == "Dashboard":
    st.title("📊 Dashboard")
    st.caption("Your personal academic overview and study workspace")

    # -------------------- Profile (read-only; changes through AI Chat) --------------------
    st.divider()
    st.header("👤 Profile")
    st.caption("Profile details are displayed here. Ask AI Chat to change them; there are no dashboard edit controls.")
    try:
        profile = refresh_semester_from_date(get_profile())
        with st.container(border=True):
            p1, p2 = st.columns(2)
            p1.metric("Year of study", str(profile.get("current_year") or "Not set"))
            p2.metric("Current semester", str(profile.get("current_semester") or "Not set"))
            st.write(f"**Name:** {profile.get('full_name') or 'Not provided'}")
            st.write(f"**Date of birth:** {profile.get('date_of_birth') or 'Not provided'}")
            st.write(f"**Email:** {profile.get('email') or 'Not provided'}")
            st.write(f"**Contact:** {profile.get('contact') or 'Not provided'}")
            st.write(f"**School / College:** {profile.get('institution') or 'Not provided'}")
        st.caption("To update: open AI Chat and say, for example, ‘Update my college to ABC University’ or ‘Update my current semester to 5’. Email and contact can also be updated through chat.")
    except Exception as exc:
        st.error("Could not load the profile. Check that the project database is available.")
        st.caption(str(exc))

    # -------------------- Academic Section (read-only; changes through AI Chat) --------------------
    st.divider()
    st.header("🎓 Academic Section")
    st.caption("Grades, SGPA/CGPA, and stored marksheets are shown here. Add or change academic records through AI Chat only.")
    try:
        ensure_semester_academic_tables()
        grade_rows = get_semester_grade_rows()
        if grade_rows:
            all_semesters = sorted({int(row["semester"]) for row in grade_rows})
            semester_metrics = []
            for sem in all_semesters:
                sem_rows = [row for row in grade_rows if int(row["semester"]) == sem]
                sgpa = semester_gpa(sem_rows)
                semester_metrics.append({"Semester": sem, "Subjects": len(sem_rows), "SGPA": round(sgpa, 2) if sgpa is not None else "N/A", "Credits": sum(float(row.get("credits") or 0) for row in sem_rows)})
            overall_cgpa = semester_gpa(grade_rows)
            metric1, metric2, metric3 = st.columns(3)
            metric1.metric("Overall CGPA", f"{overall_cgpa:.2f}" if overall_cgpa is not None else "N/A")
            metric2.metric("Semesters recorded", len(all_semesters))
            metric3.metric("Subjects recorded", len(grade_rows))
            st.subheader("Semester-wise SGPA")
            st.dataframe(semester_metrics, use_container_width=True, hide_index=True)
            st.subheader("Subject grades")
            st.dataframe([{"Semester": r["semester"], "Subject": r["subject_name"], "Code": r["subject_code"], "Credits": r["credits"], "Grade": r["grade"], "Grade points": r["grade_point"]} for r in grade_rows], use_container_width=True, hide_index=True)
        else:
            st.info("No semester grades saved yet. Add them through AI Chat, for example: ‘In semester 4, set Machine Learning grade A with 4 credits.’")

        st.subheader("📄 Stored semester marksheets")
        marksheet_rows = get_marksheet_rows()
        if marksheet_rows:
            for item in marksheet_rows:
                with st.container(border=True):
                    st.write(f"**Semester {item['semester']}** · {item['file_name']}")
                    st.caption(f"Stored: {item.get('uploaded_at') or 'date unavailable'}")
                    file_path = Path(item["file_path"])
                    if file_path.exists():
                        st.download_button("Download marksheet", data=file_path.read_bytes(), file_name=item["file_name"], key=f"download_marksheet_{item['id']}")
                    else:
                        st.caption("File missing from the study_materials/marksheets folder.")
        else:
            st.info("No marksheets are stored yet. This dashboard is read-only; marksheet upload is not available here.")
    except Exception as exc:
        st.error("Could not load the Academic Section.")
        st.caption(str(exc))

    # -------------------- Attendance & Timetable (read-only current semester) --------------------
    st.divider()
    st.header("📅 Attendance & Timetable")
    st.caption("This section shows only the current semester timetable and subject-wise attendance. All changes are made through AI Chat.")
    try:
        ensure_timetable_tables()
        current_profile = refresh_semester_from_date(get_profile())
        current_semester = int(current_profile.get("current_semester") or 1)
        st.subheader(f"Current semester: {current_semester}")
        timetable_rows = get_timetable_rows(semester=current_semester, active_only=True)
        weekday_names = {0: "Monday", 1: "Tuesday", 2: "Wednesday", 3: "Thursday", 4: "Friday", 5: "Saturday", 6: "Sunday"}
        if timetable_rows:
            st.dataframe([{"Day": weekday_names.get(r["weekday"], str(r["weekday"])), "Start": r["start_time"], "End": r["end_time"], "Subject": r["subject_name"], "Room": r.get("room") or "—"} for r in timetable_rows], use_container_width=True, hide_index=True)
            st.subheader("📊 Subject-wise attendance")
            unique_subjects = {}
            for row in timetable_rows:
                unique_subjects[int(row["subject_id"])] = row["subject_name"]
            attendance_rows = []
            for subject_id, subject_name in unique_subjects.items():
                try:
                    result = call_tool_sync("check_attendance", {"student_id": ACTIVE_STUDENT_ID, "subject_id": int(subject_id)})
                    parsed = parse_tool_result(result)
                    if isinstance(parsed, list) and len(parsed) == 1:
                        parsed = parsed[0]
                    if isinstance(parsed, dict):
                        total = parsed.get("total_classes", parsed.get("total", 0)) or 0
                        attended = parsed.get("attended_classes", parsed.get("attended", 0)) or 0
                        percentage = parsed.get("percentage")
                        if percentage is None:
                            percentage = (float(attended) / float(total) * 100) if float(total) else 0.0
                        attendance_rows.append({"Subject": subject_name, "Attended": attended, "Total classes": total, "Attendance": f"{float(percentage):.2f}%"})
                    else:
                        attendance_rows.append({"Subject": subject_name, "Attended": "N/A", "Total classes": "N/A", "Attendance": "Could not read result"})
                except Exception:
                    attendance_rows.append({"Subject": subject_name, "Attended": "N/A", "Total classes": "N/A", "Attendance": "Unavailable"})
            st.dataframe(attendance_rows, use_container_width=True, hide_index=True)
        else:
            st.info("No timetable is saved for the current semester yet. Open AI Chat to add it. Example: ‘Add Artificial Intelligence to my timetable every Monday 09:00 to 10:00, semester 5, subject ID 18.’")
        st.caption("To record attendance, use AI Chat: ‘Mark me present for today's Artificial Intelligence class’ or ‘I was absent for DBMS yesterday.’ The timetable itself never marks you present automatically.")
        st.caption("At semester end, use AI Chat to add the next semester's timetable. Previous timetable and attendance history are preserved.")
    except Exception as exc:
        st.error("Could not load Attendance & Timetable.")
        st.caption(str(exc))


    # -------------------- Academic Records --------------------

    st.divider()
    st.header("📚 Academic Records")
    st.write("Retrieve existing records through your MCP server.")

    action = st.selectbox(
        "Choose an action",
        [
            "View upcoming assignments",
            "Check attendance",
            "View marks",
            "Calculate average percentage",
            "Search study notes",
        ],
    )

    arguments = {"student_id": ACTIVE_STUDENT_ID}
    tool_name = None

    if action == "View upcoming assignments":
        tool_name = "list_upcoming_assignments"

    elif action == "Check attendance":
        subject_id = st.number_input(
            "Subject ID for records",
            min_value=1,
            value=1,
            step=1,
            key="records_subject_id",
        )
        arguments["subject_id"] = int(subject_id)
        tool_name = "check_attendance"

    elif action == "View marks":
        semester = st.number_input(
            "Semester (0 = all semesters)",
            min_value=0,
            max_value=12,
            value=0,
            step=1,
            key="records_marks_semester",
        )

        if semester != 0:
            arguments["semester"] = int(semester)

        tool_name = "view_marks"

    elif action == "Calculate average percentage":
        semester = st.number_input(
            "Semester (0 = all semesters)",
            min_value=0,
            max_value=12,
            value=0,
            step=1,
            key="records_average_semester",
        )

        if semester != 0:
            arguments["semester"] = int(semester)

        tool_name = "calculate_average_percentage"

    elif action == "Search study notes":
        keyword = st.text_input("Keyword to search for")
        arguments["keyword"] = keyword.strip()
        tool_name = "find_notes"

    if st.button("Fetch Academic Records", key="fetch_academic_records"):
        if action == "Search study notes" and not arguments["keyword"]:
            st.warning("Enter a keyword before searching your notes.")

        elif tool_name is None:
            st.error("Please choose a valid action.")

        else:
            try:
                with st.spinner("Contacting MCP server..."):
                    result = call_tool_sync(tool_name, arguments)

                st.subheader("Results")
                display_results(result)

            except Exception as exc:
                st.error("The MCP tool call failed.")
                st.exception(exc)


    # -------------------- Saved Study Materials (read-only) --------------------
    import sqlite3
    from pathlib import Path
    from src.study_services import DB_PATH

    st.divider()
    st.header("📚 Saved Study Materials")
    st.caption("Saved PDFs and generated notes are listed here. Add or update study records through AI Chat; there are no upload controls on the dashboard.")
    try:
        with sqlite3.connect(DB_PATH) as connection:
            saved_materials = connection.execute(
                "SELECT id, title, file_type, file_path FROM study_files WHERE student_id = ? ORDER BY id DESC",
                (ACTIVE_STUDENT_ID,),
            ).fetchall()
        if saved_materials:
            material_rows = []
            for material_id, title, file_type, file_path in saved_materials:
                material_rows.append({
                    "Title": title,
                    "Type": file_type,
                    "Available": "Yes" if Path(file_path).is_file() else "File missing",
                })
            st.dataframe(material_rows, use_container_width=True, hide_index=True)
        else:
            st.info("No study materials are saved yet.")
    except Exception as exc:
        st.error("Could not load saved study materials.")
        st.caption(str(exc))


    # -------------------- Ask Questions from Study Materials --------------------

    import sqlite3
    from pathlib import Path
    from src.study_services import DB_PATH

    st.header("Ask Questions from Your Study Materials")
    st.write("Choose your saved study notes and ask a question about their content.")

    with sqlite3.connect(DB_PATH) as connection:
        saved_notes = connection.execute(
            """
            SELECT id, title, file_path
            FROM study_files
            WHERE student_id = ? AND file_type = 'markdown'
            ORDER BY id DESC
            """,
            (ACTIVE_STUDENT_ID,),
        ).fetchall()

    available_notes = [
        row for row in saved_notes
        if Path(row[2]).is_file()
    ]

    if not available_notes:
        st.info(
            "No saved study notes were found in your personal library. "
            "Saved notes can be added to the project library outside this read-only dashboard."
        )
    else:
        selected_index = st.selectbox(
            "Choose study material",
            options=list(range(len(available_notes))),
            format_func=lambda i: available_notes[i][1],
            key="qa_selected_note",
        )

        question = st.text_area(
            "Ask a question",
            placeholder="For example: Explain neural networks from my notes.",
            key="qa_question",
        )

        if st.button("Ask AI", key="ask_study_materials"):
            if not question.strip():
                st.warning("Please enter a question.")
            else:
                selected_note = available_notes[selected_index]
                notes_path = Path(selected_note[2])

                try:
                    with st.spinner("Reading your notes and generating an answer..."):
                        notes_content = notes_path.read_text(
                            encoding="utf-8"
                        )

                        # Limit context size for the local model.
                        context = notes_content[:12000]

                        prompt = f"""
    You are a study assistant answering questions from a student's
    saved study material.

    Rules:
    1. Answer using only the study material provided below.
    2. Do not invent facts or claim the notes say something they do not.
    3. If the answer is not supported by the material, clearly say:
       "I could not find this information in the selected study notes."
    4. Explain concepts clearly for a college student.
    5. Use headings or bullet points when helpful.

    STUDY MATERIAL TITLE:
    {selected_note[1]}

    STUDY MATERIAL:
    <context>
    {context}
    </context>

    STUDENT QUESTION:
    {question}

    Answer based on the study material above:
    """

                        result = ollama.generate(
                            model=MODEL,
                            prompt=prompt,
                        )

                        answer = result.get("response", "").strip()

                    if answer:
                        st.subheader("AI Answer")
                        st.markdown(answer)
                        st.caption(
                            f"Source: {selected_note[1]}"
                        )
                    else:
                        st.warning("The AI model returned an empty answer.")

                except Exception as exc:
                    st.error(f"Could not answer your question: {exc}")

# -------------------- Footer --------------------

st.divider()
st.caption(
    "Student AI Assistant | Streamlit + Ollama + MCP + SQLite"
)
