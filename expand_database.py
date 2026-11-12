
import sqlite3
from pathlib import Path

DB_PATH = Path(__file__).resolve().parent / "student.db"


def expand_database():
    connection = sqlite3.connect(DB_PATH)

    try:
        connection.execute("""
            CREATE TABLE IF NOT EXISTS study_sessions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                student_id INTEGER NOT NULL,
                title TEXT NOT NULL,
                subject_id INTEGER,
                study_date TEXT NOT NULL,
                start_time TEXT,
                duration_minutes INTEGER NOT NULL DEFAULT 60,
                status TEXT NOT NULL DEFAULT 'Planned',
                notes TEXT,
                FOREIGN KEY (student_id) REFERENCES students(id),
                FOREIGN KEY (subject_id) REFERENCES subjects(id)
            )
        """)

        connection.execute("""
            CREATE INDEX IF NOT EXISTS idx_study_sessions_date
            ON study_sessions(student_id, study_date)
        """)

        connection.execute("""
            CREATE TABLE IF NOT EXISTS study_files (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                student_id INTEGER NOT NULL,
                title TEXT NOT NULL,
                file_path TEXT NOT NULL,
                file_type TEXT,
                subject_id INTEGER,
                added_at TEXT DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (student_id) REFERENCES students(id),
                FOREIGN KEY (subject_id) REFERENCES subjects(id)
            )
        """)

        connection.execute("""
            CREATE INDEX IF NOT EXISTS idx_study_files_student
            ON study_files(student_id)
        """)

        connection.commit()
        print("Database expansion completed successfully.")

        tables = connection.execute("""
            SELECT name
            FROM sqlite_master
            WHERE type = 'table'
              AND name IN ('study_sessions', 'study_files')
            ORDER BY name
        """).fetchall()

        print("New tables:", [table[0] for table in tables])

    except Exception:
        connection.rollback()
        raise

    finally:
        connection.close()


if __name__ == "__main__":
    expand_database()
