"""Run on a disposable database. Never modifies the real student.db."""
import os
import sys
import tempfile
from datetime import date,timedelta
from pathlib import Path


def main():
    with tempfile.TemporaryDirectory(prefix='student-mcp-test-') as folder:
        os.environ['STUDENT_AI_DB_PATH']=str(Path(folder)/'smoke.db')
        from src.database import initialize_database,transaction
        from src import services as s, study_services as study
        initialize_database()
        student=s.add_student('Demo Student','demo@example.com')
        other=s.add_student('Other Student','other@example.com')
        subject=s.add_subject('Artificial Intelligence',4)
        assert s.add_subject('artificial intelligence',4)==subject
        assert len(s.list_subjects('artificial'))==1
        assert s.get_student_profile(student)['current_semester'] is None
        with transaction(write=True) as c:
            c.execute('INSERT INTO student_profile(student_id,full_name,current_semester,current_year) VALUES (?,?,?,?)',(student,'Demo Student',7,4))
            c.executemany('INSERT INTO semester_subject_grades(student_id,semester,subject_name,credits,grade,grade_point) VALUES (?,?,?,?,?,?)',[(student,4,'ML',4,'B',8),(student,6,'GenAI',3,'A+',10),(student,7,'AI',4,'A',9)])
        assert s.get_student_profile(student)['current_semester']==7
        assert s.get_gpa(student)['cgpa']==8.91
        assert s.get_gpa(student,7)['sgpa']==9.0
        assert s.get_gpa(other)['cgpa'] is None
        assert s.get_timetable(student)==[]
        today=date.today().isoformat(); future=(date.today()+timedelta(days=1)).isoformat()
        s.record_attendance(student,subject,today,'Present'); s.record_attendance(student,subject,today,'Absent')
        assert s.get_attendance_percentage(student,subject)['percentage']==50.0
        assert s.get_required_attendance(student,subject)['classes_needed']==2
        assert s.get_upcoming_assignments(student)==[]
        assignment=s.add_assignment(student,'Demo',future)
        assert s.get_upcoming_assignments(student)[0]['id']==assignment
        try:
            s.set_assignment_status(other,assignment,'Completed')
        except ValueError:
            pass
        else:
            raise AssertionError('Cross-student assignment update allowed')
        s.set_assignment_status(student,assignment,'Completed')
        assert s.get_upcoming_assignments(student)==[]
        assert len(s.get_assignments(student,'Completed'))==1
        s.add_marks(student,subject,80,100,7)
        assert s.get_average_percentage(student,7)==80.0
        assert s.get_marks(student,7)[0]['score']==80.0
        s.add_note(student,'NLP','A demo note')
        assert len(s.search_notes(student,'demo'))==1
        assert not s.search_notes(student,'missing')
        session=study.add_study_session(student,'Revision',future,'09:00',60,subject)
        assert session['success'] and len(study.get_study_schedule(student,future))==1
        assert not study.update_study_session_status(session['session_id'],'Completed',other)['success']
        assert study.update_study_session_status(session['session_id'],'Completed',student)['success']
        for bad in [lambda:s.record_attendance(student,subject,'not-a-date','Present'),lambda:s.get_upcoming_assignments(999),lambda:s.add_marks(student,subject,101,100,7),lambda:s.add_assignment(student,' ',future)]:
            try: bad()
            except ValueError: pass
            else: raise AssertionError('Invalid input accepted')
        print('PASS: database, validation, profile, GPA, attendance, assignments, marks, notes and study sessions')
        if '--mcp' in sys.argv:
            from mcp_client import get_tools_sync,call_tool_sync
            names={t['name'] for t in get_tools_sync()}
            assert len(names)==22 and {'get_student_profile','get_academic_gpa','list_assignments'}<=names,names
            assert call_tool_sync('get_student_profile',{'student_id':student})['current_semester']==7
            assert call_tool_sync('get_academic_gpa',{'student_id':student})['cgpa']==8.91
            assert call_tool_sync('list_upcoming_assignments',{'student_id':student})==[]
            result=call_tool_sync('create_assignment',{'student_id':student,'title':'MCP demo','deadline':future})
            assert result['success'],result
            rows=call_tool_sync('list_upcoming_assignments',{'student_id':student})
            assert isinstance(rows,list) and rows[0]['title']=='MCP demo',rows
            call_tool_sync('create_assignment',{'student_id':student,'title':'MCP demo 2','deadline':future})
            assert len(call_tool_sync('list_upcoming_assignments',{'student_id':student}))==2
            assert call_tool_sync('update_assignment_status',{'student_id':student,'assignment_id':result['assignment_id'],'status':'Completed'})['success']
            print('PASS: MCP discovery, profile, GPA, empty/single/multiple records, write and read-back')
        print('All requested smoke checks passed; temporary database removed on exit.')


if __name__=='__main__':
    main()
