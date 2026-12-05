"""Study session services using the same database as the rest of the app."""
from datetime import date, datetime
from src.database import DB_PATH, transaction
from src.services import iso_date, text_value, positive_int, require_student, require_subject


def add_study_session(student_id:int,title:str,study_date:str,start_time:str='',duration_minutes:int=60,subject_id:int|None=None,notes:str='')->dict:
    try:
        title=text_value(title,'Title'); study_date=iso_date(study_date)
        if start_time:
            if datetime.strptime(start_time,'%H:%M').strftime('%H:%M')!=start_time:
                raise ValueError('Use time in HH:MM format')
        positive_int(duration_minutes,'Duration')
        with transaction(write=True) as conn:
            require_student(conn,student_id)
            if subject_id is not None:
                require_subject(conn,subject_id)
            cursor=conn.execute("INSERT INTO study_sessions(student_id,title,subject_id,study_date,start_time,duration_minutes,status,notes) VALUES (?,?,?,?,?,?,'Planned',?)",(student_id,title,subject_id,study_date,start_time or None,duration_minutes,notes.strip()))
            session_id=cursor.lastrowid
        return {'success':True,'session_id':session_id,'title':title,'study_date':study_date,'start_time':start_time or 'Not specified','duration_minutes':duration_minutes,'status':'Planned'}
    except Exception as exc:
        return {'success':False,'error':str(exc)}


def get_study_schedule(student_id:int,study_date:str|None=None)->list:
    if study_date is not None:
        iso_date(study_date)
    with transaction() as conn:
        require_student(conn,student_id)
        operator='=' if study_date else '>='
        return [dict(r) for r in conn.execute(f'SELECT id,title,subject_id,study_date,start_time,duration_minutes,status,notes FROM study_sessions WHERE student_id=? AND study_date {operator} ? ORDER BY study_date,start_time,id',(student_id,study_date or date.today().isoformat()))]


def update_study_session_status(session_id:int,status:str,student_id:int|None=None)->dict:
    try:
        status=text_value(status,'Status').title()
        if status not in ('Planned','Completed','Skipped'):
            raise ValueError('Status must be Planned, Completed, or Skipped')
        with transaction(write=True) as conn:
            if student_id is not None:
                require_student(conn,student_id)
                cur=conn.execute('UPDATE study_sessions SET status=? WHERE id=? AND student_id=?',(status,session_id,student_id))
            else:
                # Legacy single-user callers are preserved; this is not authorization.
                cur=conn.execute('UPDATE study_sessions SET status=? WHERE id=?',(status,session_id))
            if cur.rowcount!=1:
                raise ValueError('Study session not found')
        return {'success':True,'session_id':session_id,'status':status}
    except Exception as exc:
        return {'success':False,'error':str(exc)}
