
import sqlite3
from src.database import DB_PATH

connection = sqlite3.connect(DB_PATH)

try:
    rows = connection.execute(
        """
        SELECT rowid, student_id, semester, subject_name
        FROM semester_subject_grades
        WHERE LOWER(TRIM(subject_name)) IN (
            'generative ai subject',
            'semester 6, subject generative ai'
        )
        """
    ).fetchall()

    print("Records selected for removal:")
    for row in rows:
        print(row)

    if not rows:
        print("No matching records found. Nothing deleted.")
    else:
        confirm = input(
            "If these are the two incorrect records, type DELETE: "
        )

        if confirm == "DELETE":
            connection.executemany(
                "DELETE FROM semester_subject_grades WHERE rowid = ?",
                [(row[0],) for row in rows],
            )
            connection.commit()
            print(f"Deleted {len(rows)} records.")
        else:
            print("Cancelled. No records deleted.")
finally:
    connection.close()
