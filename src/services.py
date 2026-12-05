"""Academic services. No model calls or Streamlit dependencies."""
import math
import re
from datetime import date
from src.database import transaction


def text_value(value, label):
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f'{label} cannot be empty')
    return value.strip()


def iso_date(value):
    try:
        parsed = date.fromisoformat(value)
        if parsed.isoformat() != value:
            raise ValueError
        return value
    except (ValueError, TypeError):
        raise ValueError('Use a valid date in YYYY-MM-DD format') from None


def positive_int(value, label):
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise ValueError(f'{label} must be a positive integer')
    return value


def require_student(conn, student_id):
    row = conn.execute('SELECT id, name, email FROM students WHERE id=?', (student_id,)).fetchone()
    if row is None:
        raise ValueError(f'Student {student_id} does not exist')
    return row


def require_subject(conn, subject_id):
    row = conn.execute('SELECT id, name, credits FROM subjects WHERE id=?', (subject_id,)).fetchone()
    if row is None:
        raise ValueError(f'Subject {subject_id} does not exist')
    return row


def add_student(name, email):
    name = text_value(name, 'Name')
    email = text_value(email, 'Email').lower()
    if not re.fullmatch(r'[^\s@]+@[^\s@]+\.[^\s@]+', email):
        raise ValueError('Enter a valid email address')
    with transaction(write=True) as conn:
        if conn.execute('SELECT 1 FROM students WHERE email=? COLLATE NOCASE', (email,)).fetchone():
            raise ValueError('A student with this email already exists')
        return conn.execute('INSERT INTO students(name,email) VALUES (?,?)', (name,email)).lastrowid


def add_subject(name, credits):
    name = ' '.join(text_value(name,'Subject name').split())
    positive_int(credits,'Credits')
    with transaction(write=True) as conn:
        matches = conn.execute('SELECT id,credits FROM subjects WHERE name=? COLLATE NOCASE ORDER BY id', (name,)).fetchall()
        if matches:
            if len(matches) > 1:
                raise ValueError('Multiple existing subjects match; use an explicit subject ID')
            if matches[0]['credits'] != credits:
                raise ValueError('Subject exists with a different credit value')
            return matches[0]['id']
        return conn.execute('INSERT INTO subjects(name,credits) VALUES (?,?)',(name,credits)).lastrowid


def list_subjects(query=''):
    with transaction() as conn:
        rows = conn.execute('SELECT id,name,credits FROM subjects WHERE instr(lower(name), lower(?)) > 0 OR ? = \'\' ORDER BY name,id', (query.strip(),query.strip())).fetchall()
        return [dict(r) for r in rows]


def record_attendance(student_id, subject_id, attendance_date, status):
    attendance_date = iso_date(attendance_date)
    status = text_value(status,'Status').title()
    if status not in ('Present','Absent'):
        raise ValueError('Status must be Present or Absent')
    with transaction(write=True) as conn:
        require_student(conn, student_id)
        require_subject(conn, subject_id)
        # Preserve existing per-record semantics: multiple classes on one day are possible.
        return conn.execute('INSERT INTO attendance(student_id,subject_id,date,status) VALUES (?,?,?,?)', (student_id,subject_id,attendance_date,status)).lastrowid


def get_attendance_percentage(student_id, subject_id):
    with transaction() as conn:
        require_student(conn,student_id)
        require_subject(conn,subject_id)
        row=conn.execute("SELECT COUNT(*) AS total, SUM(CASE WHEN status='Present' THEN 1 ELSE 0 END) AS attended FROM attendance WHERE student_id=? AND subject_id=?",(student_id,subject_id)).fetchone()
    total, attended = row['total'], row['attended'] or 0
    return {'total_classes':total,'attended_classes':attended,'percentage':round(100*attended/total,2) if total else 0.0}


def get_required_attendance(student_id, subject_id, target_percentage=75):
    if not math.isfinite(target_percentage) or not 0 < target_percentage < 100:
        raise ValueError('Target percentage must be between 0 and 100 (exclusive)')
    result = get_attendance_percentage(student_id,subject_id)
    total, attended = result['total_classes'], result['attended_classes']
    needed = max(0, math.ceil((target_percentage*total-100*attended)/(100-target_percentage))) if total else 0
    message = ('Record attendance first.' if not total else
               f'Attend the next {needed} classes consecutively to reach your target.' if needed else
               'You have reached your target. Attend future classes to maintain it.')
    return {'total_classes':total,'attended_classes':attended,'current_percentage':result['percentage'], 'target_percentage':target_percentage,'classes_needed':needed,'message':message}


def add_assignment(student_id,title,deadline):
    title, deadline = text_value(title,'Title'), iso_date(deadline)
    with transaction(write=True) as conn:
        require_student(conn,student_id)
        return conn.execute('INSERT INTO assignments(student_id,title,deadline) VALUES (?,?,?)',(student_id,title,deadline)).lastrowid


def get_upcoming_assignments(student_id):
    with transaction() as conn:
        require_student(conn,student_id)
        return [dict(r) for r in conn.execute("SELECT id,title,deadline,status FROM assignments WHERE student_id=? AND status='Pending' AND deadline>=? ORDER BY deadline,id",(student_id,date.today().isoformat()))]


def get_assignments(student_id, status='All'):
    status=text_value(status,'Status').title()
    if status not in ('All','Pending','Completed','Overdue'):
        raise ValueError('Status must be All, Pending, Completed or Overdue')
    query='SELECT id,title,deadline,status FROM assignments WHERE student_id=?'
    params=[student_id]
    if status=='Overdue':
        query += " AND status='Pending' AND deadline<?"; params.append(date.today().isoformat())
    elif status!='All':
        query += ' AND status=?'; params.append(status)
    with transaction() as conn:
        require_student(conn,student_id)
        return [dict(r) for r in conn.execute(query+' ORDER BY deadline,id',params)]


def set_assignment_status(student_id,assignment_id,status):
    status=text_value(status,'Status').title()
    if status not in ('Pending','Completed'):
        raise ValueError('Status must be Pending or Completed')
    with transaction(write=True) as conn:
        require_student(conn,student_id)
        cur=conn.execute('UPDATE assignments SET status=? WHERE id=? AND student_id=?',(status,assignment_id,student_id))
        if cur.rowcount!=1:
            raise ValueError('Assignment not found for this student')
    return {'success':True,'assignment_id':assignment_id,'status':status}


def add_marks(student_id,subject_id,score,max_score,semester):
    positive_int(semester,'Semester')
    if not math.isfinite(score) or not math.isfinite(max_score) or max_score<=0 or not 0<=score<=max_score:
        raise ValueError('Marks must be finite; maximum positive and score between zero and maximum')
    with transaction(write=True) as conn:
        require_student(conn,student_id)
        require_subject(conn,subject_id)
        return conn.execute('INSERT INTO marks(student_id,subject_id,score,max_score,semester) VALUES (?,?,?,?,?)',(student_id,subject_id,score,max_score,semester)).lastrowid


def get_marks(student_id,semester=None):
    query='SELECT s.name AS subject,m.score,m.max_score,m.semester FROM marks m JOIN subjects s ON s.id=m.subject_id WHERE m.student_id=?'
    params=[student_id]
    if semester is not None:
        positive_int(semester,'Semester'); query+=' AND m.semester=?'; params.append(semester)
    with transaction() as conn:
        require_student(conn,student_id)
        return [dict(r) for r in conn.execute(query+' ORDER BY m.semester,s.name,m.id',params)]


def get_average_percentage(student_id,semester=None):
    rows=get_marks(student_id,semester)
    maximum=sum(r['max_score'] for r in rows)
    return round(100*sum(r['score'] for r in rows)/maximum,2) if maximum else 0.0


def add_note(student_id,title,content):
    title,content=text_value(title,'Title'),text_value(content,'Content')
    with transaction(write=True) as conn:
        require_student(conn,student_id)
        return conn.execute('INSERT INTO notes(student_id,title,content) VALUES (?,?,?)',(student_id,title,content)).lastrowid


def search_notes(student_id,keyword):
    with transaction() as conn:
        require_student(conn,student_id)
        return [dict(r) for r in conn.execute('SELECT id,title,content FROM notes WHERE student_id=? AND (instr(lower(title),lower(?))>0 OR instr(lower(content),lower(?))>0 OR ?=\'\') ORDER BY id DESC',(student_id,keyword,keyword,keyword))]


def get_student_profile(student_id):
    with transaction() as conn:
        student=require_student(conn,student_id)
        row=conn.execute('SELECT full_name,institution,current_year,current_semester,semester_start_date FROM student_profile WHERE student_id=?',(student_id,)).fetchone()
    result=dict(row) if row else {'full_name':None,'institution':None,'current_year':None,'current_semester':None,'semester_start_date':None}
    result['full_name']=result['full_name'] or student['name']
    result['student_id']=student_id
    return result


def get_semester_grades(student_id,semester=None):
    query='SELECT semester,subject_name,subject_code,credits,grade,grade_point FROM semester_subject_grades WHERE student_id=?'
    params=[student_id]
    if semester is not None:
        positive_int(semester,'Semester'); query+=' AND semester=?'; params.append(semester)
    with transaction() as conn:
        require_student(conn,student_id)
        return [dict(r) for r in conn.execute(query+' ORDER BY semester,subject_name',params)]


def get_gpa(student_id,semester=None):
    rows=get_semester_grades(student_id,semester)
    for r in rows:
        if not math.isfinite(r['credits']) or r['credits']<=0 or not math.isfinite(r['grade_point']) or not 0<=r['grade_point']<=10:
            raise ValueError('Invalid stored grade points or credits; correct the grade records first')
    def weighted(group):
        credits=sum(r['credits'] for r in group)
        return round(sum(r['credits']*r['grade_point'] for r in group)/credits,2) if credits else None
    groups=[{'semester':s,'sgpa':weighted([r for r in rows if r['semester']==s])} for s in sorted({r['semester'] for r in rows})]
    return {'student_id':student_id,'semester':semester,'cgpa':weighted(rows) if semester is None else None,'sgpa':weighted(rows) if semester is not None else None,'semesters':groups,'subjects_recorded':len(rows),'credits_recorded':sum(r['credits'] for r in rows),'note':'Calculated from recorded grades only, not necessarily official or complete.'}


def get_timetable(student_id,semester=None):
    if semester is None:
        semester=get_student_profile(student_id)['current_semester']
        if semester is None:
            raise ValueError('Current semester is not set; specify a semester')
    positive_int(semester,'Semester')
    with transaction() as conn:
        require_student(conn,student_id)
        return [dict(r) for r in conn.execute('SELECT id,academic_year,semester,subject_id,subject_name,weekday,start_time,end_time,room FROM semester_timetable WHERE student_id=? AND semester=? AND active=1 ORDER BY weekday,start_time,subject_name',(student_id,semester))]
