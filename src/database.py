"""Shared SQLite access; existing tables and records are preserved."""
import os
import sqlite3
from contextlib import contextmanager
from pathlib import Path

DEFAULT_DB_PATH = Path(__file__).resolve().parent.parent / 'student.db'
DB_PATH = Path(os.environ.get('STUDENT_AI_DB_PATH', str(DEFAULT_DB_PATH))).expanduser().resolve()


def get_connection():
    connection = sqlite3.connect(DB_PATH, timeout=15)
    connection.row_factory = sqlite3.Row
    connection.execute('PRAGMA foreign_keys = ON')
    connection.execute('PRAGMA busy_timeout = 15000')
    return connection


@contextmanager
def transaction(write=False):
    connection = get_connection()
    try:
        with connection:
            if write:
                connection.execute('BEGIN IMMEDIATE')
            yield connection
    finally:
        connection.close()


def initialize_database():
    with transaction() as conn:
        conn.executescript('''
        CREATE TABLE IF NOT EXISTS students (
            id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, email TEXT UNIQUE NOT NULL);
        CREATE TABLE IF NOT EXISTS subjects (
            id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, credits INTEGER NOT NULL CHECK(credits > 0));
        CREATE TABLE IF NOT EXISTS attendance (
            id INTEGER PRIMARY KEY AUTOINCREMENT, student_id INTEGER NOT NULL, subject_id INTEGER NOT NULL,
            date TEXT NOT NULL, status TEXT NOT NULL CHECK(status IN ('Present','Absent')),
            FOREIGN KEY(student_id) REFERENCES students(id), FOREIGN KEY(subject_id) REFERENCES subjects(id));
        CREATE TABLE IF NOT EXISTS assignments (
            id INTEGER PRIMARY KEY AUTOINCREMENT, student_id INTEGER NOT NULL, title TEXT NOT NULL,
            deadline TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'Pending' CHECK(status IN ('Pending','Completed')),
            FOREIGN KEY(student_id) REFERENCES students(id));
        CREATE TABLE IF NOT EXISTS marks (
            id INTEGER PRIMARY KEY AUTOINCREMENT, student_id INTEGER NOT NULL, subject_id INTEGER NOT NULL,
            score REAL NOT NULL CHECK(score >= 0), max_score REAL NOT NULL CHECK(max_score > 0),
            semester INTEGER NOT NULL CHECK(semester > 0), CHECK(score <= max_score),
            FOREIGN KEY(student_id) REFERENCES students(id), FOREIGN KEY(subject_id) REFERENCES subjects(id));
        CREATE TABLE IF NOT EXISTS notes (
            id INTEGER PRIMARY KEY AUTOINCREMENT, student_id INTEGER NOT NULL, title TEXT NOT NULL, content TEXT NOT NULL,
            FOREIGN KEY(student_id) REFERENCES students(id));
        CREATE TABLE IF NOT EXISTS study_sessions (
            id INTEGER PRIMARY KEY AUTOINCREMENT, student_id INTEGER NOT NULL, title TEXT NOT NULL,
            subject_id INTEGER, study_date TEXT NOT NULL, start_time TEXT, duration_minutes INTEGER NOT NULL DEFAULT 60,
            status TEXT NOT NULL DEFAULT 'Planned', notes TEXT,
            FOREIGN KEY(student_id) REFERENCES students(id), FOREIGN KEY(subject_id) REFERENCES subjects(id));
        CREATE TABLE IF NOT EXISTS study_files (
            id INTEGER PRIMARY KEY AUTOINCREMENT, student_id INTEGER NOT NULL, title TEXT NOT NULL,
            file_path TEXT NOT NULL, file_type TEXT, subject_id INTEGER, added_at TEXT DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY(student_id) REFERENCES students(id), FOREIGN KEY(subject_id) REFERENCES subjects(id));
        CREATE TABLE IF NOT EXISTS student_profile (
            student_id INTEGER PRIMARY KEY, full_name TEXT, date_of_birth TEXT, email TEXT, contact TEXT,
            institution TEXT, current_year INTEGER, current_semester INTEGER, semester_start_date TEXT,
            updated_at TEXT DEFAULT CURRENT_TIMESTAMP, FOREIGN KEY(student_id) REFERENCES students(id));
        CREATE TABLE IF NOT EXISTS semester_subject_grades (
            id INTEGER PRIMARY KEY AUTOINCREMENT, student_id INTEGER NOT NULL, semester INTEGER NOT NULL,
            subject_name TEXT NOT NULL, subject_code TEXT DEFAULT '', credits REAL NOT NULL DEFAULT 1,
            grade TEXT NOT NULL, grade_point REAL NOT NULL, updated_at TEXT DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(student_id, semester, subject_name));
        CREATE TABLE IF NOT EXISTS semester_marksheets (
            id INTEGER PRIMARY KEY AUTOINCREMENT, student_id INTEGER NOT NULL, semester INTEGER NOT NULL,
            file_name TEXT NOT NULL, file_path TEXT NOT NULL, uploaded_at TEXT DEFAULT CURRENT_TIMESTAMP);
        CREATE TABLE IF NOT EXISTS semester_timetable (
            id INTEGER PRIMARY KEY AUTOINCREMENT, student_id INTEGER NOT NULL, academic_year TEXT NOT NULL,
            semester INTEGER NOT NULL, subject_id INTEGER NOT NULL, subject_name TEXT NOT NULL, weekday INTEGER NOT NULL,
            start_time TEXT NOT NULL, end_time TEXT NOT NULL, room TEXT DEFAULT '', active INTEGER NOT NULL DEFAULT 1,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(student_id, academic_year, semester, subject_id, weekday, start_time));
        CREATE TABLE IF NOT EXISTS semester_timetable_status (
            student_id INTEGER NOT NULL, semester INTEGER NOT NULL, confirmed INTEGER NOT NULL DEFAULT 0,
            asked_at TEXT, PRIMARY KEY(student_id, semester));
        CREATE INDEX IF NOT EXISTS idx_study_sessions_date ON study_sessions(student_id, study_date);
        CREATE INDEX IF NOT EXISTS idx_study_files_student ON study_files(student_id);
        CREATE INDEX IF NOT EXISTS idx_attendance_student_subject ON attendance(student_id, subject_id);
        CREATE INDEX IF NOT EXISTS idx_assignments_student_deadline ON assignments(student_id, deadline);
        ''')


if __name__ == '__main__':
    initialize_database()
    print(f'Database initialized: {DB_PATH}')
