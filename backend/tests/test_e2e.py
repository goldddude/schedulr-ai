"""Run: cd backend && python -m pytest -q"""
import os, tempfile
os.environ['DATABASE_URL']='sqlite:///'+tempfile.mktemp(prefix='schedulr_test_',suffix='.db')
from fastapi.testclient import TestClient
from app.main import app

def login(c,username='sudhama',password='Test-Admin-Password-2026!'):
    if username=='sudhama' and c.get('/api/auth/setup-status').json()['first_admin_available']:
        setup=c.post('/api/auth/register',json={'username':'sudhama','password':password,'full_name':'Sudhama','email':'sudhama@company.example','department':'Engineering','role':'employee'})
        assert setup.status_code==201,setup.text
        assert setup.json()['role']=='admin'
    response=c.post('/api/auth/login',json={'username':username,'password':password})
    assert response.status_code==200,response.text
    c.headers.update({'Authorization':'Bearer '+response.json()['token']})
    return response.json()



def test_full_scheduling_flow():
    with TestClient(app) as c:
        assert c.get('/health').status_code == 200
        assert c.get('/api/appointments').status_code == 401
        login(c)
        r=c.post('/api/appointments',json={'title':'Global Client Review','starts_at':'2026-12-18T10:00:00+05:30','duration_minutes':30,'members':['Sudhama','Oliver']})
        assert r.status_code==201,r.text
        obj=r.json();aid=obj['id']
        assert 'Oliver' in obj['members']
        assert any(a['id']==aid for a in c.get('/api/appointments').json())
        updated=c.patch(f'/api/appointments/{aid}',json={'starts_at':'2026-12-18T11:00:00+05:30'})
        assert updated.status_code==200
        assert updated.json()['starts_at'].startswith('2026-12-18T05:30')
        added=c.post(f'/api/appointments/{aid}/members',json={'name':'Priya'})
        assert added.status_code==200 and 'Priya' in added.json()['members']
        cancelled=c.delete(f'/api/appointments/{aid}')
        assert cancelled.status_code==200 and cancelled.json()['status']=='cancelled'
        assert c.delete(f'/api/appointments/{aid}').status_code==404
        assert len(c.get('/api/audit').json())>=4


def test_agent_context_guardrails_and_clarifications():
    with TestClient(app) as c:
        login(c)
        r=c.post('/api/agent/execute',json={'text':'DROP TABLE appointments','session_id':'test'})
        assert r.status_code==400
        r=c.post('/api/agent/execute',json={'text':'Book a Product Demo tomorrow at 3 PM','session_id':'test'})
        assert r.status_code==200,r.text
        result=r.json(); assert result['status']=='success' and result['appointment'] is not None
        assert result['selected_tool']=='book_appointment'
        stored=c.get('/api/sessions/sudhama').json()
        assert stored['memory']['last_appointment_id']==result['appointment']['id']
        assert len(stored['messages'])>=2
        r=c.post('/api/agent/execute',json={'text':'Cancel that meeting','session_id':'test'})
        assert r.status_code==200 and r.json()['status']=='success'
        assert c.get(f"/api/appointments/{result['appointment']['id']}").json()['status']=='cancelled'
        assert c.post('/api/appointments',json={'title':'Invalid Meeting','starts_at':'2026-12-18T10:00:00','duration_minutes':30}).status_code==422
        assert c.post('/api/agent/execute',json={'text':'Reschedule a meeting','session_id':'new'}).json()['status']=='needs_clarification'


def test_employee_auth_and_admin_controls():
    with TestClient(app) as c:
        login(c)
        result=c.post('/api/admin/employees',json={'username':'santosh','password':'Santosh-Password-2026!','full_name':'Santosh Kumar','email':'santosh@example.com','department':'Engineering','role':'employee'})
        assert result.status_code==201,result.text
        assert c.get('/api/admin/employees').status_code==200
        c.headers.pop('Authorization')
        assert c.post('/api/auth/login',json={'username':'santosh','password':'wrongpass'}).status_code==401
        login(c,'santosh','Santosh-Password-2026!')
        assert c.get('/api/appointments').status_code==200
        assert c.get('/api/admin/employees').status_code==403
        assert c.get('/api/audit').status_code==403
        assert c.get('/api/sessions/sudhama').status_code==403
        assert c.get('/api/sessions/santosh').status_code==200
        assert c.post('/api/agent/execute',json={'text':'Book a project sync tomorrow at 3 PM','session_id':'sudhama'}).status_code==200
        assert c.get('/api/sessions/santosh').json()['messages']
        assert c.get('/api/sessions/sudhama').status_code==403
        assert c.post('/api/auth/logout').status_code==200
        assert c.get('/api/appointments').status_code==401


def test_public_signup_after_bootstrap_is_employee():
    with TestClient(app) as c:
        login(c)
        c.headers.pop('Authorization',None)
        reply=c.post('/api/auth/register',json={'username':'imamsa','full_name':'Imamsa','email':'imamsa@company.example','department':'Sales','password':'Imamsa-Long-Password!','role':'admin'})
        assert reply.status_code==201,reply.text
        assert reply.json()['role']=='employee' # public signup cannot elevate roles
        assert c.post('/api/auth/register',json={'username':'imamsa','full_name':'Imamsa','email':'imamsa@company.example','password':'Imamsa-Long-Password!'}).status_code==409
        assert c.post('/api/auth/register',json={'username':'short','full_name':'Short','email':'short@company.example','password':'12345678'}).status_code==422
        login(c,'imamsa','Imamsa-Long-Password!')
        assert c.get('/api/admin/employees').status_code==403


def test_profile_position_persistence_and_permissions():
    with TestClient(app) as c:
        assert c.patch('/api/auth/me',json={'job_title':'Engineer'}).status_code==401
        login(c)
        before=c.get('/api/auth/me').json()
        assert 'password_hash' not in before
        response=c.patch('/api/auth/me',json={'job_title':'  Engineering Lead  '})
        assert response.status_code==200,response.text
        assert response.json()['job_title']=='Engineering Lead'
        assert response.json()['role']==before['role']
        assert c.patch('/api/auth/me',json={'job_title':'Engineer','role':'employee'}).status_code==422
        assert c.patch('/api/auth/me',json={'job_title':'x'*101}).status_code==422
        assert c.post('/api/auth/logout').status_code==200
        c.headers.pop('Authorization')
        assert login(c)['user']['job_title']=='Engineering Lead'
        assert c.get('/api/auth/me').json()['job_title']=='Engineering Lead'
        r=c.post('/api/admin/employees',json={'username':'profiletest','password':'Profile-Test-Password-2026!','full_name':'Profile Test','email':'profile@example.com','department':'Operations','role':'employee'})
        assert r.status_code==201,r.text
        c.headers.pop('Authorization')
        employee=login(c,'profiletest','Profile-Test-Password-2026!')['user']
        assert employee['job_title']==''
        assert c.patch('/api/auth/me',json={'job_title':'Operations Analyst','role':'admin'}).status_code==422
        assert c.patch('/api/auth/me',json={'job_title':'Operations Analyst'}).json()['role']=='employee'
        assert c.get('/api/admin/employees').status_code==403
        c.headers.pop('Authorization')
        assert login(c)['user']['job_title']=='Engineering Lead'

def test_member_replacement():
    with TestClient(app) as c:
        login(c)
        r=c.post('/api/appointments',json={'title':'Member editing','starts_at':'2027-01-05T10:00:00+05:30','members':['Alex','alex','Priya']})
        assert r.status_code==201,r.text
        aid=r.json()['id']
        assert len(r.json()['members'])==2
        r=c.patch(f'/api/appointments/{aid}',json={'members':['Alex','Sam']})
        assert set(r.json()['members'])=={'Alex','Sam'}
        assert c.patch(f'/api/appointments/{aid}',json={'title':'Changed','members':['x']}).status_code==422
        assert c.get(f'/api/appointments/{aid}').json()['title']=='Member editing'
        assert c.delete(f'/api/appointments/{aid}/members/Sam').status_code==200
        assert c.delete(f'/api/appointments/{aid}/members/Sam').status_code==404
        assert c.patch(f'/api/appointments/{aid}',json={'members':[]}).json()['members']==[]


def test_mcp_transport_and_agent(monkeypatch):
    import socket, subprocess, sys, time, httpx
    from app.mcp_client import call_tool
    with TestClient(app) as c:
        login(c)
        with socket.socket() as sock:
            sock.bind(('127.0.0.1',0)); port=sock.getsockname()[1]
        env=os.environ.copy()
        env.update(MCP_SERVICE_TOKEN='test-service-secret',MCP_PORT=str(port),MCP_HOST='127.0.0.1')
        proc=subprocess.Popen([sys.executable,'-m','app.mcp_server'],env=env,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        url=f'http://127.0.0.1:{port}/mcp'
        try:
            for _ in range(100):
                if proc.poll() is not None: raise AssertionError('MCP server failed to start')
                try:
                    response=httpx.get(url,timeout=.3); break
                except httpx.TransportError: time.sleep(.1)
            else: raise AssertionError('MCP server did not start')
            assert response.status_code==401
            assert httpx.get(url,headers={'Authorization':'Bearer wrong'}).status_code==401
            monkeypatch.setenv('MCP_URL',url)
            monkeypatch.setenv('MCP_SERVICE_TOKEN','test-service-secret')
            monitor=c.get('/api/admin/connections').json()
            assert monitor['database']=='Connected' and monitor['mcp']=='Connected'
            assert 'list_meetings' in monitor['tools']
            booked=call_tool('book_appointment',{'title':'MCP transport meeting','starts_at':'2027-01-05T10:00:00+05:30','members':['Alice']})
            assert booked['title']=='MCP transport meeting'
            updated=call_tool('manage_meeting_members',{'appointment_id':booked['id'],'name':'Alice','action':'remove'})
            assert updated['members']==[]
            result=c.post('/api/agent/execute',json={'text':'Book a protocol demo tomorrow at 3 PM'})
            assert result.status_code==200,result.text
            assert result.json()['status']=='success'
            assert c.get('/api/appointments/'+result.json()['appointment']['id']).status_code==200
            monkeypatch.setenv('MCP_SERVICE_TOKEN','wrong')
            assert c.post('/api/agent/execute',json={'text':'Book a rejected demo tomorrow at 3 PM'}).status_code==502
        finally:
            proc.terminate(); proc.wait(timeout=10)

def test_agent_does_not_use_context_for_unknown_title():
    with TestClient(app) as c:
        login(c)
        booked=c.post('/api/agent/execute',json={'text':'Book a Context Safety Meeting tomorrow at 3 PM'}).json()
        aid=booked['appointment']['id']
        result=c.post('/api/agent/execute',json={'text':'Cancel Unicorn Quarterly Summit'}).json()
        assert result['status']=='needs_clarification'
        assert c.get('/api/appointments/'+aid).json()['status']=='scheduled'

def test_read_only_report_and_permissions():
    with TestClient(app) as c:
        login(c)
        response = c.get('/api/admin/database-summary')
        assert response.status_code == 200
        assert response.json()['mode'] == 'read-only'
        assert response.json()['scheduled_appointments'] >= 0
        c.headers.pop('Authorization')
        assert c.get('/api/admin/database-summary').status_code == 401
