"""Schedulr API — REST and agent share the same validated scheduling service."""
import os, re, uuid, json, secrets, hashlib, hmac
from datetime import datetime, timedelta, timezone
from contextlib import contextmanager
from pathlib import Path
from typing import Optional
from zoneinfo import ZoneInfo
from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, ConfigDict
from sqlalchemy import create_engine, text
from sqlalchemy.exc import IntegrityError

DB_URL = os.getenv('DATABASE_URL', 'sqlite:///' + str((Path(__file__).resolve().parents[2] / 'schedulr_local.db').as_posix()))
engine = create_engine(DB_URL, pool_pre_ping=True, pool_size=5 if not DB_URL.startswith('sqlite') else 5)
app = FastAPI(title='Schedulr AI', version='1.0.0', description='Appointment scheduling with REST and MCP interfaces')
app.add_middleware(CORSMiddleware, allow_origins=os.getenv('CORS_ORIGINS','*').split(','), allow_credentials=False, allow_methods=['*'], allow_headers=['*'])
DEFAULT_TZ='Asia/Kolkata'

class AppointmentInput(BaseModel):
    title: str = Field(min_length=2,max_length=120)
    starts_at: datetime
    duration_minutes: int = Field(default=30,ge=15,le=480)
    members: list[str] = Field(default_factory=list,max_length=30)
    description: str = Field(default='', max_length=1000)

class AppointmentPatch(BaseModel):
    title: Optional[str] = Field(default=None,min_length=2,max_length=120)
    starts_at: Optional[datetime] = None
    duration_minutes: Optional[int] = Field(default=None,ge=15,le=480)
    description: Optional[str] = Field(default=None,max_length=1000)
    members: Optional[list[str]] = Field(default=None,max_length=30)

class MemberInput(BaseModel):
    name: str = Field(min_length=2,max_length=80)
    email: Optional[str] = Field(default=None,max_length=160)

class AgentInput(BaseModel):
    text: str = Field(min_length=2,max_length=1000)
    session_id: str = Field(default='sudhama',min_length=1,max_length=80)

class AddAttendee(BaseModel):
    name: str = Field(min_length=2,max_length=80)

class Credentials(BaseModel):
    username: str = Field(min_length=3,max_length=80)
    password: str = Field(min_length=8,max_length=150)

class EmployeeCreate(Credentials):
    full_name: str = Field(min_length=2,max_length=80)
    email: Optional[str] = Field(default=None,max_length=160)
    department: str = Field(default='Engineering',max_length=80)
    role: str = Field(default='employee',pattern='^(admin|employee)$')

class ProfilePatch(BaseModel):
    model_config = ConfigDict(extra='forbid')
    job_title: str = Field(max_length=100)

def password_hash(password:str,salt:str|None=None):
    salt=salt or secrets.token_hex(16)
    value=hashlib.pbkdf2_hmac('sha256',password.encode(),bytes.fromhex(salt),260000).hex()
    return f'{salt}${value}'

def password_valid(password,stored):
    try:
        salt,_=stored.split('$',1)
        return hmac.compare_digest(password_hash(password,salt),stored)
    except (ValueError,TypeError):return False

def safe_user(row):
    data=rowdict(row)
    data.pop('password_hash',None)
    return data

def current_user(token):
    if not token:return None
    digest=hashlib.sha256(token.encode()).hexdigest()
    with engine.connect() as con:
        r=con.execute(text("""SELECT u.id,u.username,u.full_name,u.email,u.department,u.role,u.active,COALESCE(p.job_title, '') AS job_title
          FROM login_sessions s JOIN users u ON s.user_id=u.id LEFT JOIN user_profiles p ON p.user_id=u.id
          WHERE s.token_hash=:hash AND s.expires_at>:now AND u.active=1"""),{'hash':digest,'now':now()}).first()
        return rowdict(r) if r else None

@app.middleware('http')
async def require_auth(request:Request,call_next):
    path=request.url.path
    public=path in ('/health','/api/auth/login','/api/auth/register','/api/auth/setup-status','/openapi.json','/docs','/docs/oauth2-redirect','/redoc')
    if not path.startswith('/api/') or public:
        return await call_next(request)
    token=request.headers.get('authorization','')
    identity=current_user(token[7:].strip()) if token.lower().startswith('bearer ') else None
    if not identity:
        return JSONResponse({'detail':'Sign in to access this resource'},status_code=401)
    request.state.user=identity
    if (path.startswith('/api/admin/') or path=='/api/audit' or path=='/api/executions') and identity['role']!='admin':
        return JSONResponse({'detail':'Administrator access required'},status_code=403)
    if path.startswith('/api/sessions/') and identity['role']!='admin' and path.split('/')[-1]!=identity['username']:
        return JSONResponse({'detail':'Cannot access another employee session'},status_code=403)
    return await call_next(request)

@app.get('/api/auth/setup-status')
def setup_status():
    """Only the first registered user on a fresh database becomes the workspace admin."""
    with engine.connect() as con:
        admin_exists = bool(con.execute(text("SELECT id FROM users WHERE role='admin' LIMIT 1")).first())
    return {'first_admin_available': not admin_exists, 'self_registration': 'prototype_enabled'}

@app.post('/api/auth/register',status_code=201)
def register(data:EmployeeCreate):
    """Prototype self-signup. First account is admin; all later registrations employees.

    Open self-registration is intentionally ONLY for an assessment demonstration.
    """
    username=data.username.strip().lower()
    if not re.fullmatch(r'[a-z][a-z0-9_.-]{2,39}',username):
        raise HTTPException(422,'Username must be 3–40 characters and start with a letter')
    if len(data.password)<12:
        raise HTTPException(422,'Use at least 12 characters for your password')
    if '@' not in (data.email or ''):
        raise HTTPException(422,'Enter a valid email address')
    with engine.begin() as con:
        if con.execute(text('SELECT id FROM users WHERE username=:name'),{'name':username}).first():
            raise HTTPException(409,'Username is already taken')
        # If an admin account already exists, public signup CANNOT grant admin privileges.
        first = not bool(con.execute(text("SELECT id FROM users WHERE role='admin' LIMIT 1")).first())
        role='admin' if first else 'employee'
        new_id=uid()
        con.execute(text('INSERT INTO users (id,username,full_name,email,department,role,password_hash,active) VALUES (:id,:username,:full_name,:email,:department,:role,:hash,1)'),{
            'id':new_id,'username':username,'full_name':data.full_name.strip(),'email':data.email.strip(),
            'department':data.department.strip() or 'Engineering','role':role,'hash':password_hash(data.password)})
        audit('user.registered',{'username':username,'role':role},con)
    return {'username':username,'role':role,'message':'Your workspace account has been created. Please sign in.'}

@app.post('/api/auth/login')
def login(data:Credentials):
    with engine.begin() as con:
        row=con.execute(text("SELECT u.*, COALESCE(p.job_title, '') AS job_title FROM users u LEFT JOIN user_profiles p ON p.user_id=u.id WHERE u.username=:name"),{'name':data.username.lower()}).first()
        if not row or not bool(row.active) or not password_valid(data.password,row.password_hash):
            raise HTTPException(401,'Invalid username or password')
        token=secrets.token_urlsafe(40)
        expires=(datetime.now(timezone.utc)+timedelta(hours=8)).isoformat()
        con.execute(text('INSERT INTO login_sessions VALUES (:id,:uid,:hash,:expires)'),{'id':uid(),'uid':row.id,'hash':hashlib.sha256(token.encode()).hexdigest(),'expires':expires})
        return {'token':token,'user':safe_user(row),'expires_at':expires}

@app.get('/api/auth/me')
def me(request:Request):return request.state.user

@app.patch('/api/auth/me')
def update_profile(data:ProfilePatch,request:Request):
    identity=request.state.user
    job_title=data.job_title.strip()
    with engine.begin() as con:
        con.execute(text("""INSERT INTO user_profiles (user_id,job_title) VALUES (:id,:title)
            ON CONFLICT (user_id) DO UPDATE SET job_title=excluded.job_title"""),{'id':identity['id'],'title':job_title})
    return {**identity,'job_title':job_title}

@app.post('/api/auth/logout')
def logout(request:Request):
    digest=hashlib.sha256(request.headers['authorization'][7:].strip().encode()).hexdigest()
    with engine.begin() as con:con.execute(text('DELETE FROM login_sessions WHERE token_hash=:hash'),{'hash':digest})
    return {'status':'signed_out'}

@app.get('/api/admin/employees')
def admin_employees():
    with engine.connect() as con:
        return [safe_user(r) for r in con.execute(text('SELECT * FROM users ORDER BY full_name'))]

@app.post('/api/admin/employees',status_code=201)
def admin_create_employee(data:EmployeeCreate,request:Request):
    with engine.begin() as con:
        if con.execute(text('SELECT id FROM users WHERE username=:name'),{'name':data.username.lower()}).first():
            raise HTTPException(409,'Username already exists')
        user_id=uid()
        con.execute(text("""INSERT INTO users (id,username,full_name,email,department,role,password_hash,active)
           VALUES (:id,:username,:full_name,:email,:department,:role,:hash,1)"""),{'id':user_id,'username':data.username.lower(),'full_name':data.full_name,'email':data.email,'department':data.department,'role':data.role,'hash':password_hash(data.password)})
        audit('user.created',{'username':data.username.lower(),'role':data.role,'by':request.state.user['username']},con)
    return {'id':user_id,'username':data.username.lower(),'full_name':data.full_name,'role':data.role}

@app.patch('/api/admin/employees/{user_id}')
def admin_set_employee(user_id:str,data:dict,request:Request):
    if set(data)-{'active','department'}:raise HTTPException(422,'Only active and department are editable here')
    if not data:raise HTTPException(422,'No changes supplied')
    if 'active' in data and not isinstance(data['active'],bool):raise HTTPException(422,'active must be boolean')
    if 'department' in data and (not isinstance(data['department'],str) or len(data['department'])>80):raise HTTPException(422,'Invalid department')
    if user_id==request.state.user['id'] and data.get('active') is False:raise HTTPException(409,'Cannot deactivate your own account')
    changes={k:(int(v) if k=='active' else v) for k,v in data.items()}
    changes['id']=user_id
    with engine.begin() as con:
        if not con.execute(text('SELECT id FROM users WHERE id=:id'),{'id':user_id}).first():raise HTTPException(404,'Employee not found')
        con.execute(text('UPDATE users SET '+','.join(f'{k}=:{k}' for k in changes if k!='id')+' WHERE id=:id'),changes)
        if data.get('active') is False:con.execute(text('DELETE FROM login_sessions WHERE user_id=:id'),{'id':user_id})
        audit('user.updated',{'id':user_id,'changes':data,'by':request.state.user['username']},con)
    return {'status':'updated'}


def now(): return datetime.now(timezone.utc).isoformat()
def uid(): return str(uuid.uuid4())
def rowdict(row): return dict(row._mapping)
def init_db():
    with engine.begin() as con:
        con.execute(text('CREATE TABLE IF NOT EXISTS members (id VARCHAR(50) PRIMARY KEY, name VARCHAR(80) NOT NULL UNIQUE, email VARCHAR(160))'))
        con.execute(text('CREATE TABLE IF NOT EXISTS appointments (id VARCHAR(50) PRIMARY KEY, title VARCHAR(120) NOT NULL, starts_at VARCHAR(45) NOT NULL, duration_minutes INTEGER NOT NULL, description TEXT NOT NULL, status VARCHAR(20) NOT NULL, created_at VARCHAR(45) NOT NULL)'))
        con.execute(text('CREATE TABLE IF NOT EXISTS appointment_members (appointment_id VARCHAR(50) NOT NULL, member_id VARCHAR(50) NOT NULL, PRIMARY KEY(appointment_id,member_id))'))
        con.execute(text('CREATE TABLE IF NOT EXISTS audit_events (id VARCHAR(50) PRIMARY KEY, event_type VARCHAR(100) NOT NULL, details TEXT NOT NULL, created_at VARCHAR(45) NOT NULL)'))
        con.execute(text('CREATE TABLE IF NOT EXISTS sessions (session_id VARCHAR(80) PRIMARY KEY, context_json TEXT NOT NULL, updated_at VARCHAR(45) NOT NULL)'))
        con.execute(text('CREATE TABLE IF NOT EXISTS conversation_messages (id VARCHAR(50) PRIMARY KEY, session_id VARCHAR(80) NOT NULL, role VARCHAR(15) NOT NULL, message TEXT NOT NULL, created_at VARCHAR(45) NOT NULL)'))
        con.execute(text('CREATE TABLE IF NOT EXISTS execution_steps (id VARCHAR(50) PRIMARY KEY, session_id VARCHAR(80) NOT NULL, tool VARCHAR(80) NOT NULL, steps_json TEXT NOT NULL, created_at VARCHAR(45) NOT NULL)'))
        con.execute(text('CREATE TABLE IF NOT EXISTS users (id VARCHAR(50) PRIMARY KEY,username VARCHAR(80) UNIQUE NOT NULL,full_name VARCHAR(80) NOT NULL,email VARCHAR(160),department VARCHAR(80),role VARCHAR(20) NOT NULL,password_hash VARCHAR(200) NOT NULL,active INTEGER NOT NULL)'))
        con.execute(text('CREATE TABLE IF NOT EXISTS login_sessions (id VARCHAR(50) PRIMARY KEY,user_id VARCHAR(50) NOT NULL,token_hash VARCHAR(64) UNIQUE NOT NULL,expires_at VARCHAR(45) NOT NULL)'))
        con.execute(text('CREATE TABLE IF NOT EXISTS user_profiles (user_id VARCHAR(50) PRIMARY KEY,job_title VARCHAR(100) NOT NULL, FOREIGN KEY(user_id) REFERENCES users(id))'))
        # Initial admin is created interactively via /api/auth/register, not by a
        # command-line password or a committed default credential.

def audit(kind, details, con=None):
    params={'id':uid(),'kind':kind,'details':json.dumps(details,default=str),'at':now()}
    if con is not None: con.execute(text('INSERT INTO audit_events VALUES (:id,:kind,:details,:at)'),params)
    else:
        with engine.begin() as c: c.execute(text('INSERT INTO audit_events VALUES (:id,:kind,:details,:at)'),params)

def get_or_create_member(con,name,email=None):
    name=name.strip()
    if not 2<=len(name)<=80: raise HTTPException(422,'Invalid member name')
    r=con.execute(text('SELECT id FROM members WHERE LOWER(name)=LOWER(:name)'),{'name':name}).first()
    if r:return r[0]
    mid=uid()
    con.execute(text('INSERT INTO members VALUES (:id,:name,:email)'),{'id':mid,'name':name,'email':email})
    return mid

def appointment_from_row(con,row):
    d=rowdict(row)
    d['members']=[r[0] for r in con.execute(text('SELECT m.name FROM members m JOIN appointment_members am ON am.member_id=m.id WHERE am.appointment_id=:id ORDER BY m.name'),{'id':d['id']})]
    return d

def fetch_one(aid):
    with engine.connect() as con:
        r=con.execute(text('SELECT * FROM appointments WHERE id=:id'),{'id':aid}).first()
        if not r:raise HTTPException(404,'Appointment not found')
        return appointment_from_row(con,r)

def list_appointments():
    with engine.connect() as con:
        return [appointment_from_row(con,r) for r in con.execute(text('SELECT * FROM appointments ORDER BY starts_at'))]

def validate_time(dt):
    if dt.tzinfo is None: raise HTTPException(422,'Timezone offset is required')
    return dt.astimezone(timezone.utc).isoformat()

def create_appointment(data: AppointmentInput):
    start=validate_time(data.starts_at); aid=uid()
    with engine.begin() as con:
        con.execute(text('INSERT INTO appointments VALUES (:id,:title,:start,:duration,:description,:status,:created)'),{'id':aid,'title':data.title.strip(),'start':start,'duration':data.duration_minutes,'description':data.description,'status':'scheduled','created':now()})
        for mid in dict.fromkeys(get_or_create_member(con, name) for name in data.members):
            con.execute(text('INSERT INTO appointment_members VALUES (:aid,:mid)'),{'aid':aid,'mid':mid})
        audit('appointment.created',{'id':aid,'title':data.title},con)
    return fetch_one(aid)

def edit_appointment(aid,patch:AppointmentPatch):
    updates=patch.model_dump(exclude_none=True)
    member_names=updates.pop('members', None)
    if not updates and member_names is None:return fetch_one(aid)
    if 'starts_at' in updates:updates['starts_at']=validate_time(updates['starts_at'])
    updates['id']=aid
    columns={k for k in updates if k!='id'}
    with engine.begin() as con:
        existing=con.execute(text('SELECT id,status FROM appointments WHERE id=:id'),{'id':aid}).first()
        if not existing:raise HTTPException(404,'Appointment not found')
        if existing[1]=='cancelled':raise HTTPException(409,'Cannot edit cancelled appointment')
        if columns:
            con.execute(text('UPDATE appointments SET '+', '.join(f'{k}=:{k}' for k in columns)+' WHERE id=:id'),updates)
        if member_names is not None:
            member_ids = list(dict.fromkeys(get_or_create_member(con, name) for name in member_names))
            con.execute(text('DELETE FROM appointment_members WHERE appointment_id=:id'), {'id': aid})
            for mid in member_ids:
                con.execute(text('INSERT INTO appointment_members VALUES (:aid,:mid)'), {'aid': aid, 'mid': mid})
        audit('appointment.updated',{'id':aid,'fields':list(columns) + (['members'] if member_names is not None else [])},con)
    return fetch_one(aid)

def cancel_appointment(aid):
    with engine.begin() as con:
        r=con.execute(text("UPDATE appointments SET status='cancelled' WHERE id=:id AND status!='cancelled'"),{'id':aid})
        if not r.rowcount:raise HTTPException(404,'Appointment not found or already cancelled')
        audit('appointment.cancelled',{'id':aid},con)
    return fetch_one(aid)

def invite_member(aid,name):
    with engine.begin() as con:
        found=con.execute(text('SELECT id,status FROM appointments WHERE id=:id'),{'id':aid}).first()
        if not found:raise HTTPException(404,'Appointment not found')
        if found[1]=='cancelled':raise HTTPException(409,'Cancelled meeting cannot accept members')
        mid=get_or_create_member(con,name)
        exists=con.execute(text('SELECT member_id FROM appointment_members WHERE appointment_id=:aid AND member_id=:mid'),{'aid':aid,'mid':mid}).first()
        if not exists:con.execute(text('INSERT INTO appointment_members VALUES (:aid,:mid)'),{'aid':aid,'mid':mid})
        audit('appointment.member_added',{'id':aid,'name':name},con)
    return fetch_one(aid)

def remove_member(aid, name):
    with engine.begin() as con:
        found = con.execute(text('SELECT status FROM appointments WHERE id=:id'), {'id': aid}).first()
        if not found: raise HTTPException(404, 'Appointment not found')
        if found[0] == 'cancelled': raise HTTPException(409, 'Cancelled meeting cannot be changed')
        member = con.execute(text('SELECT id FROM members WHERE LOWER(name)=LOWER(:name)'), {'name': name.strip()}).first()
        if not member: raise HTTPException(404, 'Attendee not found')
        result = con.execute(text('DELETE FROM appointment_members WHERE appointment_id=:aid AND member_id=:mid'), {'aid': aid, 'mid': member[0]})
        if not result.rowcount: raise HTTPException(404, 'Attendee not found in appointment')
        audit('appointment.member_removed', {'id': aid, 'name': name}, con)
    return fetch_one(aid)

def seed():
    with engine.connect() as con:
        if con.execute(text('SELECT COUNT(*) FROM appointments')).scalar():return
    today=datetime.now(ZoneInfo(DEFAULT_TZ)).replace(hour=9,minute=0,second=0,microsecond=0)
    weekday=today.weekday(); monday=today-timedelta(days=weekday)
    entries=[('Team Standup',0,9,0,30,['Sudhama','Priya','Ram','Emma']),('Client Strategy Call',0,10,0,60,['Sudhama','Oliver']),('Product Sync',0,11,0,60,['Sudhama','Emma','Imamsa']),('1:1 – Santosh',0,13,0,30,['Sudhama','Santosh']),('API Review',0,14,0,60,['Ram','Imamsa']),('Design Review',0,16,30,60,['Sudhama','Priya','Ram','Emma']),('Engineering Sync',1,11,0,60,['Ram','Oliver','Emma']),('Discovery with Maya',2,10,0,45,['Sudhama','Maya']),('Partner Check-in',3,15,0,30,['Priya','Daniel']),('Sprint Planning',4,11,0,60,['Sudhama','Ram','Santosh'])]
    for title,offset,h,minute,duration,members in entries:
        d=monday+timedelta(days=offset); d=d.replace(hour=h,minute=minute)
        create_appointment(AppointmentInput(title=title,starts_at=d,duration_minutes=duration,members=members))

@app.on_event('startup')
def startup(): init_db(); seed()

@app.get('/health')
def health():
    with engine.connect() as con: con.execute(text('SELECT 1'))
    return {'api':'ready','db':'connected','mcp':'separate-service','guardrails':'parameterized','time':now()}

@app.get('/api/appointments')
def appointments(): return list_appointments()
@app.get('/api/appointments/{appointment_id}')
def appointment(appointment_id:str):return fetch_one(appointment_id)
@app.post('/api/appointments',status_code=201)
def book(data:AppointmentInput):return create_appointment(data)
@app.patch('/api/appointments/{appointment_id}')
def modify(appointment_id:str,data:AppointmentPatch):return edit_appointment(appointment_id,data)
@app.delete('/api/appointments/{appointment_id}')
def delete(appointment_id:str):return cancel_appointment(appointment_id)
@app.post('/api/appointments/{appointment_id}/members')
def add_attendee(appointment_id:str,data:AddAttendee):return invite_member(appointment_id,data.name)
@app.delete('/api/appointments/{appointment_id}/members/{name}')
def delete_attendee(appointment_id:str,name:str):return remove_member(appointment_id,name)
@app.get('/api/members')
def members():
    with engine.connect() as con:return [rowdict(r) for r in con.execute(text('SELECT * FROM members ORDER BY name'))]
@app.post('/api/members',status_code=201)
def create_member(data:MemberInput):
    with engine.begin() as con:
        mid=get_or_create_member(con,data.name,data.email)
        audit('member.created',{'name':data.name,'id':mid},con)
    return {'id':mid,'name':data.name,'email':data.email}
@app.get('/api/audit')
def audit_events(limit:int=Query(default=30,ge=1,le=200)):
    with engine.connect() as con:
        return [{**rowdict(r),'details':json.loads(r.details)} for r in con.execute(text('SELECT * FROM audit_events ORDER BY created_at DESC LIMIT :limit'),{'limit':limit})]
@app.get('/api/sessions/{session_id}')
def get_session(session_id:str):
    with engine.connect() as con:
        r=con.execute(text('SELECT context_json FROM sessions WHERE session_id=:id'),{'id':session_id}).first()
        msgs=con.execute(text('SELECT role,message,created_at FROM conversation_messages WHERE session_id=:id ORDER BY created_at DESC LIMIT 30'),{'id':session_id})
        return {'session_id':session_id,'memory':json.loads(r[0]) if r else {'timezone':DEFAULT_TZ,'preferred_duration':30},'messages':[rowdict(x) for x in msgs]}
@app.get('/api/executions')
def executions(session_id:str='sudhama'):
    with engine.connect() as con:
        return [{**rowdict(r),'steps':json.loads(r.steps_json)} for r in con.execute(text('SELECT * FROM execution_steps WHERE session_id=:sid ORDER BY created_at DESC LIMIT 15'),{'sid':session_id})]

DANGER=re.compile(r'\b(drop|truncate|alter|delete\s+from|update\s+\w+\s+set|union\s+select|insert\s+into)\b',re.I)

def parse_local_time(message):
    local=datetime.now(ZoneInfo(DEFAULT_TZ))
    lower=message.lower()
    if 'tomorrow' in lower: local+=timedelta(days=1)
    elif 'next week' in lower: local+=timedelta(days=7)
    else:
        for day,num in [('monday',0),('tuesday',1),('wednesday',2),('thursday',3),('friday',4),('saturday',5),('sunday',6)]:
            if day in lower:
                delta=(num-local.weekday())%7
                local+=timedelta(days=delta or (7 if 'next' in lower else 0));break
    dm=re.search(r'\b(20\d{2})-(\d{1,2})-(\d{1,2})\b',lower)
    if dm:
        try: local=local.replace(year=int(dm[1]),month=int(dm[2]),day=int(dm[3]))
        except ValueError:raise HTTPException(422,'Invalid date')
    tm=re.search(r'\b(?:at|to|for)\s+(\d{1,2})(?::(\d{2}))?\s*(am|pm)\b',lower)
    if not tm:tm=re.search(r'\b(\d{1,2}):(\d{2})\s*(am|pm)\b',lower)
    if not tm:return None
    if not 1 <= int(tm[1]) <= 12: raise HTTPException(422,'Invalid time')
    h=int(tm[1])%12+(12 if tm[3]=='pm' else 0)
    if h>23 or int(tm[2] or 0)>59:raise HTTPException(422,'Invalid time')
    return local.replace(hour=h,minute=int(tm[2] or 0),second=0,microsecond=0)

def find_named_meeting(lower,context):
    with engine.connect() as con:
        rows=[appointment_from_row(con,r) for r in con.execute(text("SELECT * FROM appointments WHERE status='scheduled' ORDER BY starts_at"))]
    matches=[r for r in rows if r['title'].lower() in lower or (len(r['title'])>4 and all(word in lower for word in r['title'].lower().split()))]
    if not matches:
        matches=[r for r in rows if any(w in lower for w in re.findall(r'[a-z]{4,}',r['title'].lower()) if w not in ('with','meeting','call'))]
    if not matches and re.search(r'\b(that|this|it|the last)\b', lower) and context.get('last_appointment_id'):
        matches=[r for r in rows if r['id']==context['last_appointment_id']]
    return matches

def scheduling_tool(name, **arguments):
    """Use MCP when configured; never silently fall back after a transport failure."""
    if os.getenv('MCP_URL'):
        from .mcp_client import call_tool
        return call_tool(name, arguments)
    if name == 'book_appointment': return create_appointment(AppointmentInput(**arguments))
    if name == 'reschedule_appointment': return edit_appointment(arguments['appointment_id'], AppointmentPatch(starts_at=arguments['starts_at']))
    if name == 'cancel_meeting': return cancel_appointment(arguments['appointment_id'])
    if name == 'manage_meeting_members': return invite_member(arguments['appointment_id'], arguments['name'])
    if name == 'list_meetings': return list_appointments()
    raise ValueError('Unsupported scheduling operation')

def execute_agent(req:AgentInput):
    message=req.text.strip(); lower=message.lower(); session_id=req.session_id
    steps=[{'step':'Interpret request','status':'complete','detail':'Intent and parameters extracted'}]
    with engine.connect() as con:
        row=con.execute(text('SELECT context_json FROM sessions WHERE session_id=:id'),{'id':session_id}).first()
    ctx=json.loads(row[0]) if row else {'timezone':DEFAULT_TZ,'preferred_duration':30,'user':'Sudhama'}
    if DANGER.search(message):
        audit('agent.blocked_unsafe_request',{'session_id':session_id,'request':message})
        raise HTTPException(400,'Unsafe database command blocked; direct SQL execution is not available')
    if re.search(r'\b(reschedule|move|shift|postpone)\b',lower):intent='reschedule_appointment'
    elif re.search(r'\b(cancel|delete meeting|remove meeting)\b',lower):intent='cancel_appointment'
    elif re.search(r'\b(invite|add (?:a )?member|add .* to (?:the )?meeting)\b',lower):intent='manage_member'
    elif re.search(r'\b(book|schedule|create|set up)\b',lower):intent='book_appointment'
    else:intent='check_availability'
    steps.append({'step':'Select scheduling operation','status':'complete','detail':intent})
    status='needs_clarification'; appt=None; response=''; parsed_time=parse_local_time(message)
    try:
        if intent=='book_appointment':
            if not parsed_time:response='What date and time should I book this for? Please include an AM/PM time.'
            else:
                title_match=re.search(r'(?:book|schedule|create|set up)\s+(?:a\s+)?(?:\d+[\s-]*minute\s+)?(.+?)(?:\s+(?:tomorrow|on\s+\w+day|next\s+\w+day|at\s+\d|for\s+\d|20\d{2}-\d{2}-\d{2})|$)',message,re.I)
                title=(title_match.group(1).strip() if title_match else 'New meeting').strip(' .')
                title=re.sub(r'^(?:a|an)\s+','',title,flags=re.I)
                duration_match=re.search(r'\b(\d{2,3})[\s-]*(?:minute|min)\b',lower)
                duration=int(duration_match[1]) if duration_match else ctx.get('preferred_duration',30)
                names=re.search(r'\bwith\s+(.+?)(?:\s+(?:tomorrow|on\s+|next\s+|at\s+|for\s+)|$)',message,re.I)
                attendees=[n.strip().title() for n in re.split(r',|\s+and\s+',names[1])] if names else []
                appt=scheduling_tool('book_appointment',title=title or 'New meeting',starts_at=parsed_time.isoformat(),duration_minutes=duration,members=attendees)
                status='success';response=f'Booked “{appt["title"]}” for {parsed_time.strftime("%a, %d %b at %I:%M %p")} ({duration} min).'
        elif intent in ('reschedule_appointment','cancel_appointment','manage_member'):
            matches=find_named_meeting(lower,ctx)
            if len(matches)==0:response='Which appointment should I change? Mention its title.'
            elif len(matches)>1:response='I found multiple matching appointments. Please specify the exact meeting title.'
            elif intent=='reschedule_appointment':
                if not parsed_time:response='What new date and time should I use? Include AM or PM.'
                else:
                    appt=scheduling_tool('reschedule_appointment',appointment_id=matches[0]['id'],starts_at=parsed_time.isoformat())
                    status="success";response=f'Rescheduled “{appt["title"]}” to {parsed_time.strftime("%a, %d %b at %I:%M %p")}.'
                    invite_match=re.search(r'\b(?:invite|add)\s+([a-zA-Z][a-zA-Z ]{1,50}?)(?:\s+to\b|$)',message,re.I)
                    if invite_match:
                        name=invite_match[1].strip()
                        appt=scheduling_tool('manage_meeting_members',appointment_id=appt['id'],name=name)
                        steps.append({'step':'Invite attendee','status':'complete','detail':name})
                        response+=f" Added {name} as an attendee."
            elif intent=='cancel_appointment':
                appt=scheduling_tool('cancel_meeting',appointment_id=matches[0]['id']);status='success';response=f'Cancelled “{appt["title"]}”.'
            else:
                mm=re.search(r'(?:invite|add)\s+([a-zA-Z][a-zA-Z ]{1,50}?)(?:\s+to\b|\s+into\b|$)',message,re.I)
                if not mm:response='Who should I invite? For example: Invite Priya to Design Review.'
                else:
                    name=mm[1].strip();appt=scheduling_tool('manage_meeting_members',appointment_id=matches[0]['id'],name=name);status='success';response=f'Added {name} to “{appt["title"]}”.'
        else:
            matches=find_named_meeting(lower,ctx)
            if matches:response='Found: '+', '.join(f'{r["title"]} ({r["starts_at"][:16]})' for r in matches[:5]);status='success'
            else:response='You can ask me to book, reschedule, cancel, invite a member, or check meetings. Include a meeting name and time for changes.';status='success'
    except HTTPException: raise
    steps.append({'step':'Validate and execute','status':'complete' if status=='success' else 'waiting','detail':response})
    steps.append({'step':'Record and respond','status':'complete','detail':'Auditable execution result'})
    if appt:ctx['last_appointment_id']=appt['id'];ctx['last_meeting_title']=appt['title']
    ctx['last_intent']=intent
    with engine.begin() as con:
        existing=con.execute(text('SELECT session_id FROM sessions WHERE session_id=:sid'),{'sid':session_id}).first()
        if existing:con.execute(text('UPDATE sessions SET context_json=:ctx, updated_at=:at WHERE session_id=:sid'),{'ctx':json.dumps(ctx),'at':now(),'sid':session_id})
        else:con.execute(text('INSERT INTO sessions VALUES (:sid,:ctx,:at)'),{'sid':session_id,'ctx':json.dumps(ctx),'at':now()})
        for role,msg in [('user',message),('assistant',response)]:
            con.execute(text('INSERT INTO conversation_messages VALUES (:id,:sid,:role,:msg,:at)'),{'id':uid(),'sid':session_id,'role':role,'msg':msg,'at':now()})
        con.execute(text('INSERT INTO execution_steps VALUES (:id,:sid,:tool,:steps,:at)'),{'id':uid(),'sid':session_id,'tool':intent,'steps':json.dumps(steps),'at':now()})
        audit('agent.executed',{'intent':intent,'status':status,'session_id':session_id,'appointment_id':appt['id'] if appt else None},con)
    return {'status':status,'selected_tool':intent,'message':response,'appointment':appt,'steps':steps,'session_id':session_id,'memory':ctx}

@app.post('/api/agent/execute')
def agent(req:AgentInput,request:Request):
    req.session_id=request.state.user['username']
    return execute_agent(req)

@app.get('/api/admin/connections')
async def connection_status():
    import asyncio
    from .mcp_client import probe_tools

    try:
        with engine.connect() as con:
            con.execute(text('SELECT 1'))
        database = 'Connected'
    except Exception:
        database = 'Unavailable'

    tools = []
    mcp_status = 'Not configured'
    if os.getenv('MCP_URL'):
        try:
            tools = await asyncio.wait_for(probe_tools(), timeout=5)
            mcp_status = 'Connected'
        except Exception:
            mcp_status = 'Connection check failed'
    return {'database': database, 'mcp': mcp_status, 'tools': tools}

@app.get('/api/admin/database-summary')
def database_summary():
    """Run a fixed report in a database-enforced read-only transaction."""
    with engine.connect() as con:
        if engine.dialect.name == 'sqlite':
            con.exec_driver_sql('PRAGMA query_only = ON')
            try:
                count = con.execute(text("SELECT COUNT(*) FROM appointments WHERE status=:status"), {'status': 'scheduled'}).scalar_one()
            finally:
                con.exec_driver_sql('PRAGMA query_only = OFF')
        else:
            with con.begin():
                con.exec_driver_sql('SET TRANSACTION READ ONLY')
                count = con.execute(text("SELECT COUNT(*) FROM appointments WHERE status=:status"), {'status': 'scheduled'}).scalar_one()
    return {'scheduled_appointments': count, 'mode': 'read-only'}
