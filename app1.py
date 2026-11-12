import json
import re
from datetime import date as dt_date, timedelta

import ollama
import streamlit as st

from mcp_client import call_tool_sync

# -------------------- Configuration --------------------

MODEL = "llama3.2:1b"

SYSTEM_PROMPT = """
You are Student AI Assistant.

Help students understand academic records, attendance, assignments,
marks, subjects, and study notes.

Answer general questions naturally and concisely.
Never invent academic records, names, email addresses, or IDs.
Never claim an action succeeded unless a real tool result confirms it.
Do not create or modify records in the chat.
For actual records, direct the user to the Academic Records section.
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

if st.session_state.current_page == "Dashboard":
    st.title("📊 Dashboard")
    st.write("Welcome to your personal academic dashboard!")

    # We will add attendance, assignments, marks,
    # deadlines, and study materials here.

    st.stop()

# Your existing AI Chat code should continue below this point.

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
    """Identify academic requests that should use real MCP tools."""

    text = prompt.lower()

    student_match = re.search(
        r"\bstudent(?:\s+id)?\s*[:#]?\s*(\d+)\b", text
    )
    subject_match = re.search(
        r"\bsubject(?:\s+id)?\s*[:#]?\s*(\d+)\b", text
    )

    student_id = int(student_match.group(1)) if student_match else None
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
                    "Please include your student ID. Example: "
                    "'Schedule AI revision for student 18 tomorrow "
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
                    "Please include your student ID, for example: "
                    "'Show my study schedule for student 18 today.'"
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
                "question": "Please include your student ID, for example: "
                            "'Add an assignment for student 18 titled MCP Project "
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
                            "'Add an assignment for student 18 titled MCP Project "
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
                "question": "Please include your student ID, for example: "
                            "'Save a note titled Python Revision for student 18 "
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
                            "Example: 'Save a note titled Python Revision for "
                            "student 18 with content Python supports lists.'"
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
                "question": "Please include your student ID, for example: "
                            "'Find my notes about MCP for student 18.'"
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
                "question": "Please include your student ID, for example: "
                            "'Show upcoming assignments for student 18.'"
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
                "question": "Please include both IDs, for example: "
                            "'Check attendance for student 18 subject 18.'"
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
                "question": "Please include your student ID, for example: "
                            "'Calculate average percentage for student 18.'"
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
                "question": "Please include your student ID, for example: "
                            "'Show marks for student 18.'"
            }

        return {
            "tool": "view_marks",
            "arguments": {"student_id": student_id},
            "description": "marks records",
        }

    return None



for message in st.session_state.chat_history:
    with st.chat_message(message["role"]):
        st.markdown(message["content"])


if prompt := st.chat_input("Ask me about your studies..."):
    st.session_state.chat_history.append(
        {"role": "user", "content": prompt}
    )

    with st.chat_message("user"):
        st.markdown(prompt)

    with st.chat_message("assistant"):
        with st.spinner("Thinking..."):
            try:
                request = detect_academic_request(prompt)

                if request and "question" in request:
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
                            answer = ""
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
                                f"- **Student ID:** {request['arguments']['student_id']}\n"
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
                                    f"**Student ID:** {request['arguments']['student_id']}\n\n"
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


# -------------------- Student Dashboard --------------------

st.divider()
st.header("📊 Student Dashboard")
st.write("View assignments, marks, and attendance in one place.")

dashboard_student_id = st.number_input(
    "Dashboard Student ID",
    min_value=1,
    value=18,
    step=1,
    key="dashboard_student_id",
)

if st.button("Load Dashboard", key="load_dashboard"):
    try:
        with st.spinner("Loading academic data..."):
            assignments_result = call_tool_sync(
                "list_upcoming_assignments",
                {"student_id": int(dashboard_student_id)},
            )

            marks_result = call_tool_sync(
                "view_marks",
                {"student_id": int(dashboard_student_id)},
            )

            average_result = call_tool_sync(
                "calculate_average_percentage",
                {"student_id": int(dashboard_student_id)},
            )

        assignments = parse_tool_result(assignments_result)
        marks = parse_tool_result(marks_result)
        average_records = parse_tool_result(average_result)

        pending_count = sum(
            1
            for item in assignments
            if isinstance(item, dict)
            and str(item.get("status", "")).lower() == "pending"
        )

        average_value = None

        for record in average_records:
            if isinstance(record, (int, float)):
                average_value = float(record)
                break

            if isinstance(record, str):
                try:
                    average_value = float(record)
                    break
                except ValueError:
                    pass

            if isinstance(record, dict):
                for key, value in record.items():
                    if "average" in key.lower() or "percentage" in key.lower():
                        try:
                            average_value = float(value)
                            break
                        except (ValueError, TypeError):
                            pass

            if average_value is not None:
                break

        st.subheader("Academic Overview")

        col1, col2, col3 = st.columns(3)

        col1.metric("Upcoming Assignments", len(assignments))
        col2.metric("Pending Assignments", pending_count)

        if average_value is not None:
            col3.metric(
                "Average Percentage",
                f"{average_value:.2f}%",
            )
        else:
            col3.metric("Average Percentage", "N/A")

        st.subheader("📝 Upcoming Assignments")
        display_results(assignments)

        st.subheader("📚 Marks")
        display_results(marks)

        st.subheader("📈 Average Performance")
        display_results(average_records)

    except Exception as exc:
        st.error("Could not load the dashboard.")
        st.exception(exc)


# -------------------- Attendance Overview --------------------

st.divider()
st.header("📅 Attendance Overview")

attendance_student_id = st.number_input(
    "Student ID for attendance",
    min_value=1,
    value=18,
    step=1,
    key="attendance_view_student_id",
)

attendance_subject_id = st.number_input(
    "Subject ID",
    min_value=1,
    value=18,
    step=1,
    key="attendance_view_subject_id",
)

if st.button("Check Attendance", key="check_attendance"):
    try:
        with st.spinner("Checking attendance..."):
            attendance_result = call_tool_sync(
                "check_attendance",
                {
                    "student_id": int(attendance_student_id),
                    "subject_id": int(attendance_subject_id),
                },
            )

        attendance_records = parse_tool_result(attendance_result)
        attendance_data = {}

        for record in attendance_records:
            if isinstance(record, dict):
                attendance_data.update(record)

        # Support common key variations in the returned data.
        normalized = {
            str(key).lower().replace(" ", "_"): value
            for key, value in attendance_data.items()
        }

        total = int(
            normalized.get("total_classes", 0) or 0
        )
        attended = int(
            normalized.get("attended_classes", 0) or 0
        )

        percentage_value = normalized.get("percentage")

        if percentage_value is None:
            percentage_value = normalized.get("attendance_percentage")

        if percentage_value is None:
            percentage = (
                attended / total * 100 if total > 0 else 0.0
            )
        else:
            percentage = float(percentage_value)

        col1, col2, col3 = st.columns(3)

        col1.metric("Total Classes", total)
        col2.metric("Attended Classes", attended)
        col3.metric(
            "Attendance",
            f"{percentage:.2f}%" if total > 0 else "N/A",
        )

        if total > 0:
            st.progress(
                max(0.0, min(percentage / 100.0, 1.0))
            )
        else:
            st.info(
                "No attendance records found for this student "
                "and subject. Record a class below to see progress."
            )

    except Exception as exc:
        st.error("Could not retrieve attendance.")
        st.exception(exc)


# -------------------- Record Attendance --------------------

st.divider()
st.header("✍️ Record Attendance")
st.warning(
    "Saving attendance changes your database. Use the correct student "
    "and subject IDs, and record only a class that actually took place."
)

with st.form("record_attendance_form"):
    record_student_id = st.number_input(
        "Student ID",
        min_value=1,
        value=18,
        step=1,
        key="record_student_id",
    )

    record_subject_id = st.number_input(
        "Subject ID",
        min_value=1,
        value=18,
        step=1,
        key="record_subject_id",
    )

    record_date = st.date_input(
        "Class Date",
        value=dt_date.today(),
        key="record_class_date",
    )

    record_status = st.selectbox(
        "Attendance Status",
        ["Present", "Absent"],
        key="record_attendance_status",
    )

    save_attendance = st.form_submit_button("Save Attendance")

if save_attendance:
    try:
        with st.spinner("Saving attendance..."):
            save_result = call_tool_sync(
                "mark_attendance",
                {
                    "student_id": int(record_student_id),
                    "subject_id": int(record_subject_id),
                    "attendance_date": record_date.isoformat(),
                    "status": record_status,
                },
            )

        st.success("The MCP server returned a response.")
        display_results(save_result)

    except Exception as exc:
        st.error("Could not record attendance.")
        st.exception(exc)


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

student_id = st.number_input(
    "Student ID for records",
    min_value=1,
    value=1,
    step=1,
    key="records_student_id",
)

arguments = {"student_id": int(student_id)}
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


# -------------------- PDF Study Materials --------------------

from datetime import datetime
from pathlib import Path
import sqlite3

from src.pdf_services import (
    PDF_DIR,
    NOTES_DIR,
    extract_pdf_text,
    register_study_file,
    safe_filename,
)

st.divider()
st.header("📚 PDF Study Materials")
st.write(
    "Upload a PDF to save the original document and generate "
    "AI-powered study notes using your local Ollama model."
)

with st.form("pdf_upload_form", clear_on_submit=False):
    pdf_student_id = st.number_input(
        "Student ID",
        min_value=1,
        value=18,
        step=1,
        key="pdf_student_id",
    )

    pdf_title = st.text_input(
        "Study material title",
        placeholder="e.g. Big Data Analytics Unit 1",
        key="pdf_title",
    )

    uploaded_pdf = st.file_uploader(
        "Choose a PDF file",
        type=["pdf"],
        key="study_pdf_upload",
    )

    process_pdf = st.form_submit_button("Save PDF and Generate Notes")

if process_pdf:
    if uploaded_pdf is None:
        st.warning("Please upload a PDF first.")

    elif not pdf_title.strip():
        st.warning("Please enter a title for your study material.")

    else:
        original_path = None
        notes_path = None

        try:
            student_id = int(pdf_student_id)
            title = pdf_title.strip()

            # Verify the student before processing the PDF.
            from src.study_services import DB_PATH

            with sqlite3.connect(DB_PATH) as connection:
                student_exists = connection.execute(
                    "SELECT id FROM students WHERE id = ?",
                    (student_id,),
                ).fetchone()

            if student_exists is None:
                st.error(
                    f"Student ID {student_id} does not exist. "
                    "Please enter an existing student ID."
                )
                st.stop()

            # Create unique filenames to avoid overwriting earlier uploads.
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
            uploaded_name = safe_filename(uploaded_pdf.name)
            original_name = f"{timestamp}_{uploaded_name}"

            original_path = PDF_DIR / original_name
            notes_path = NOTES_DIR / (
                f"{timestamp}_{Path(uploaded_name).stem}_notes.md"
            )

            with st.spinner("Saving PDF and extracting its text..."):
                original_path.write_bytes(uploaded_pdf.getvalue())
                extracted_text = extract_pdf_text(original_path)

            # Keep the prompt within a reasonable size for the local model.
            text_for_model = extracted_text[:18000]

            prompt = f"""
You are a helpful college study assistant.

Create clear, well-organized study notes from the PDF text below.

Include:
1. Topic headings and subheadings
2. Important definitions
3. Key concepts explained in simple language
4. Important formulas or examples, if present
5. A concise summary
6. Possible exam questions based on the supplied text

Use Markdown formatting. Do not invent facts that are absent
from the source. If the source text is incomplete, say so.

Study material title: {title}

PDF text:
{text_for_model}
"""

            with st.spinner(
                "Generating study notes with your local Ollama model..."
            ):
                response = ollama.generate(
                    model=MODEL,
                    prompt=prompt,
                )
                generated_notes = response["response"].strip()

            if not generated_notes:
                raise ValueError(
                    "The AI model returned empty notes. Please try again."
                )

            notes_path.write_text(
                f"# {title} — Study Notes\n\n"
                f"Source PDF: {original_path.name}\n\n"
                f"{generated_notes}\n",
                encoding="utf-8",
            )

            # Register both saved files in the existing study_files table.
            pdf_record_id = register_study_file(
                student_id=student_id,
                title=title,
                file_path=original_path,
                file_type="pdf",
            )

            notes_record_id = register_study_file(
                student_id=student_id,
                title=f"{title} - AI Notes",
                file_path=notes_path,
                file_type="markdown",
            )

            st.success("PDF saved and AI study notes generated successfully!")

            st.write("**Original PDF:**", str(original_path))
            st.write("**Generated notes:**", str(notes_path))
            st.write("**PDF database record:**", pdf_record_id)
            st.write("**Notes database record:**", notes_record_id)

            with st.expander("Preview generated study notes", expanded=True):
                st.markdown(generated_notes)

        except Exception as exc:
            st.error("Could not process this PDF.")
            st.exception(exc)


# -------------------- Ask Questions from Study Materials --------------------

import sqlite3
from pathlib import Path
from src.study_services import DB_PATH

st.header("Ask Questions from Your Study Materials")
st.write("Choose your saved study notes and ask a question about their content.")

qa_student_id = st.number_input(
    "Student ID",
    min_value=1,
    value=18,
    step=1,
    key="qa_student_id",
)

with sqlite3.connect(DB_PATH) as connection:
    saved_notes = connection.execute(
        """
        SELECT id, title, file_path
        FROM study_files
        WHERE student_id = ? AND file_type = 'markdown'
        ORDER BY id DESC
        """,
        (int(qa_student_id),),
    ).fetchall()

available_notes = [
    row for row in saved_notes
    if Path(row[2]).is_file()
]

if not available_notes:
    st.info(
        "No saved study notes were found for this student. "
        "Upload a PDF and generate notes first."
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
