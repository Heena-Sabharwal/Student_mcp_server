
import asyncio
import json
from datetime import date, timedelta
from uuid import uuid4

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


def parse_result(result, operation):
    """Parse a tool's JSON response and report errors."""
    if result.isError:
        raise RuntimeError(f"{operation} failed: {result.content}")

    for item in result.content:
        if hasattr(item, "text"):
            try:
                data = json.loads(item.text)
            except json.JSONDecodeError:
                raise RuntimeError(
                    f"{operation} returned unexpected output: {item.text}"
                )

            if isinstance(data, dict) and data.get("success") is False:
                raise RuntimeError(f"{operation} failed: {data}")

            if isinstance(data, dict) and "error" in data:
                raise RuntimeError(f"{operation} failed: {data}")

            return data

    raise RuntimeError(f"{operation} returned no text result.")


async def main():
    server_params = StdioServerParameters(
        command="python",
        args=["-m", "src.server"],
    )

    async with stdio_client(server_params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            print("Connected to Student AI Assistant MCP server.")

            uid = uuid4().hex[:8]

            # 1. Create student
            student_result = await session.call_tool(
                "create_student",
                arguments={
                    "name": "Feature Test Student",
                    "email": f"feature_{uid}@example.com",
                },
            )
            student = parse_result(student_result, "Create student")
            student_id = student["student_id"]
            print("\n1. Student created:", student)

            # 2. Create subject
            subject_result = await session.call_tool(
                "create_subject",
                arguments={
                    "name": f"AI Testing {uid}",
                    "credits": 4,
                },
            )
            subject = parse_result(subject_result, "Create subject")
            subject_id = subject["subject_id"]
            print("\n2. Subject created:", subject)

            # 3. Create an assignment due tomorrow
            deadline = (date.today() + timedelta(days=1)).isoformat()

            assignment_result = await session.call_tool(
                "create_assignment",
                arguments={
                    "student_id": student_id,
                    "title": f"AI Project Submission {uid}",
                    "deadline": deadline,
                },
            )
            assignment = parse_result(assignment_result, "Create assignment")
            print("\n3. Assignment created:", assignment)

            # 4. List upcoming assignments
            upcoming_result = await session.call_tool(
                "list_upcoming_assignments",
                arguments={"student_id": student_id},
            )
            upcoming = parse_result(upcoming_result, "List assignments")
            print("\n4. Upcoming assignments:")
            print(json.dumps(upcoming, indent=2))

            # 5. Record marks
            marks_result = await session.call_tool(
                "record_marks",
                arguments={
                    "student_id": student_id,
                    "subject_id": subject_id,
                    "score": 80,
                    "max_score": 100,
                    "semester": 7,
                },
            )
            marks = parse_result(marks_result, "Record marks")
            print("\n5. Marks recorded:", marks)

            # 6. View marks
            view_result = await session.call_tool(
                "view_marks",
                arguments={
                    "student_id": student_id,
                    "semester": 7,
                },
            )
            viewed_marks = parse_result(view_result, "View marks")
            print("\n6. Retrieved marks:")
            print(json.dumps(viewed_marks, indent=2))

            # 7. Calculate average percentage
            average_result = await session.call_tool(
                "calculate_average_percentage",
                arguments={
                    "student_id": student_id,
                    "semester": 7,
                },
            )
            average = parse_result(
                average_result, "Calculate average percentage"
            )
            print("\n7. Average percentage:")
            print(json.dumps(average, indent=2))

            # 8. Save a note
            note_result = await session.call_tool(
                "save_note",
                arguments={
                    "student_id": student_id,
                    "title": f"MCP Testing Notes {uid}",
                    "content": (
                        "MCP connects an AI assistant to tools. "
                        "The test student scored 80 out of 100."
                    ),
                },
            )
            note = parse_result(note_result, "Save note")
            print("\n8. Note saved:", note)

            # 9. Search notes
            search_result = await session.call_tool(
                "find_notes",
                arguments={
                    "student_id": student_id,
                    "keyword": "MCP",
                },
            )
            found_notes = parse_result(search_result, "Search notes")
            print("\n9. Search results:")
            print(json.dumps(found_notes, indent=2))

            print("\nAll assignment, marks, and notes tool calls completed.")


if __name__ == "__main__":
    asyncio.run(main())
