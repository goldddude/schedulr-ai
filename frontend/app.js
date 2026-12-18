'use strict';
const $=id=>document.getElementById(id);
const state={user:null,employees:[],token:sessionStorage.getItem('schedulr_token'),appointments:[],members:[],audit:[],memory:{user:'Sudhama',timezone:'Asia/Kolkata',preferred_duration:30},messages:[],steps:[],page:'workspace',view:'day',date:new Date(),backend:true,selected:null};
const escapeHtml=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const dateKey=d=>`${d.getFullYear()}-${String(d.getMonth()+1).padStart(2,'0')}-${String(d.getDate()).padStart(2,'0')}`;
const fmt=(d,opts={})=>new Intl.DateTimeFormat('en-IN',{...opts}).format(d);
const localDate=iso=>new Date(iso);
const mins=d=>d.getHours()*60+d.getMinutes();
const shortTime=d=>fmt(d,{hour:'numeric',minute:'2-digit',hour12:true});
const startOfWeek=d=>{let x=new Date(d);x.setDate(x.getDate()-(x.getDay()+6)%7);x.setHours(0,0,0,0);return x};
const sameDay=(a,b)=>dateKey(a)===dateKey(b);
const hours=Array.from({length:10},(_,i)=>i+9);
const displayTime=h=>shortTime(new Date(2026,0,1,h));
function toast(msg){const t=$('toast');t.textContent=msg;t.classList.remove('hidden');clearTimeout(toast.timer);toast.timer=setTimeout(()=>t.classList.add('hidden'),3900)}
function demoSeed(){const monday=startOfWeek(new Date());const entries=[['Team Standup',0,9,0,30,['Sudhama','Priya','Ram','Emma']],['Client Strategy Call',0,10,0,60,['Sudhama','Oliver']],['Product Sync',0,11,0,60,['Sudhama','Emma','Imamsa']],['1:1 – Santosh',0,13,0,30,['Sudhama','Santosh']],['API Review',0,14,0,60,['Ram','Imamsa']],['Design Review',0,16,30,60,['Sudhama','Priya','Ram','Emma']],['Engineering Sync',1,11,0,60,['Ram','Oliver','Emma']],['Discovery with Maya',2,10,0,45,['Sudhama','Maya']],['Partner Check-in',3,15,0,30,['Priya','Daniel']],['Sprint Planning',4,11,0,60,['Sudhama','Ram','Santosh']]];return entries.map(([title,day,h,m,duration,members],i)=>{let when=new Date(monday);when.setDate(when.getDate()+day);when.setHours(h,m,0,0);return {id:'demo-'+i,title,starts_at:when.toISOString(),duration_minutes:duration,members,description:'',status:'scheduled',created_at:new Date().toISOString()}})}
function demoInit(){let saved=localStorage.getItem('schedulr-demo-appointments');state.appointments=saved?JSON.parse(saved):demoSeed();state.audit=JSON.parse(localStorage.getItem('schedulr-demo-audit')||'[]');state.memory=JSON.parse(localStorage.getItem('schedulr-demo-memory')||'{"user":"Sudhama","timezone":"Asia/Kolkata","preferred_duration":30}');state.members=[...new Set(state.appointments.flatMap(a=>a.members))].map((name,i)=>({id:'m'+i,name}));saveDemo()}
function saveDemo(){localStorage.setItem('schedulr-demo-appointments',JSON.stringify(state.appointments));localStorage.setItem('schedulr-demo-audit',JSON.stringify(state.audit));localStorage.setItem('schedulr-demo-memory',JSON.stringify(state.memory))}
async function request(path,options={}){const res=await fetch(path,{...options,headers:{'Content-Type':'application/json',...(state.token?{'Authorization':'Bearer '+state.token}:{}),...(options.headers||{})}});const data=await res.json().catch(()=>({detail:'Unknown server response'}));if(!res.ok)throw new Error(typeof data.detail==='string'?data.detail:JSON.stringify(data.detail));return data}
function logDemo(kind,details){state.audit.unshift({id:'audit-'+Date.now(),event_type:kind,details,created_at:new Date().toISOString()});saveDemo()}
async function api(path,options={}){return request(path,options)}
function demoAgent(message){const lower=message.toLowerCase();if(/drop table|truncate|delete from|alter table/i.test(message))throw Error('Unsafe database operation blocked');let intent='check_availability',result='';let appointment=null;const tm=lower.match(/(?:at|to)\s+(\d{1,2})(?::(\d{2}))?\s*(am|pm)/);let when=new Date();if(lower.includes('tomorrow'))when.setDate(when.getDate()+1);for(const [day,index] of ['sunday','monday','tuesday','wednesday','thursday','friday','saturday'].entries())if(lower.includes(day)){const diff=(index-when.getDay()+7)%7;when.setDate(when.getDate()+diff+(diff===0&&lower.includes('next')?7:0));break}if(tm)when.setHours((Number(tm[1])%12)+(tm[3]==='pm'?12:0),Number(tm[2]||0),0,0);
const matches=state.appointments.filter(a=>a.status==='scheduled'&&lower.includes(a.title.toLowerCase()));const match=matches.length===1?matches[0]:null;
if(/reschedule|move|shift|postpone/.test(lower)){intent='reschedule_appointment';if(!match)result='Which meeting should I reschedule? Include its exact title.';else if(!tm)result='What new time should I use? Include AM or PM.';else{match.starts_at=when.toISOString();appointment=match;result=`Rescheduled “${match.title}” to ${fmt(when,{weekday:'short',day:'numeric',month:'short'})} at ${shortTime(when)}.`;let invite=message.match(/\binvite\s+([a-z]+)/i);if(invite){let name=invite[1][0].toUpperCase()+invite[1].slice(1);if(!match.members.includes(name))match.members.push(name);result+=` Added ${name} as an attendee.`;}logDemo('appointment.updated',{id:match.id});}}
else if(/cancel/.test(lower)){intent='cancel_appointment';if(!match)result='Which meeting should I cancel? Include its title.';else{match.status='cancelled';appointment=match;result=`Cancelled “${match.title}”.`;logDemo('appointment.cancelled',{id:match.id})}}
else if(/invite|add member/.test(lower)){intent='manage_member';const name=message.match(/(?:invite|add)\s+([a-z]+)\s+to/i)?.[1];if(!match||!name)result='Please specify a name and meeting title, like “Invite Priya to Design Review”.';else{const n=name[0].toUpperCase()+name.slice(1);if(!match.members.includes(n))match.members.push(n);appointment=match;result=`Added ${n} to “${match.title}”.`;logDemo('appointment.member_added',{id:match.id,name:n})}}
else if(/book|schedule|create/.test(lower)){intent='book_appointment';if(!tm)result='Please specify an exact time with AM or PM.';else{let title=message.match(/(?:book|schedule|create)\s+(?:a\s+)?(.+?)(?:\s+(?:tomorrow|on\s+\w+day|at\s+\d)|$)/i)?.[1]||'New meeting';appointment={id:'demo-'+crypto.randomUUID(),title,starts_at:when.toISOString(),duration_minutes:30,members:['Sudhama'],description:'',status:'scheduled'};state.appointments.push(appointment);result=`Booked “${title}” for ${shortTime(when)}.`;logDemo('appointment.created',{id:appointment.id,title})}}
else result='Ask me to book, reschedule or cancel meetings, or invite an attendee. Use an exact meeting name and time.';
const status=appointment||intent==='check_availability'?'success':'needs_clarification';state.memory.last_intent=intent;if(appointment){state.memory.last_meeting_title=appointment.title;state.memory.last_appointment_id=appointment.id}state.messages.push({role:'user',message},{role:'assistant',message:result});logDemo('agent.executed',{intent,status});saveDemo();return {status,selected_tool:intent,message:result,appointment,steps:[{step:'Interpret request',detail:'Extract intent and parameters'},{step:'Select scheduling operation',detail:intent},{step:'Validate and execute',detail:result},{step:'Record and respond',detail:'Persistent local demo audit'}],memory:state.memory}}
async function refresh(){
  const health=await request('/health');state.backend=health.api==='ready';
  if(!state.backend)throw Error('API unavailable');
  await refreshData();
}
async function refreshData(){
  [state.appointments,state.members]=await Promise.all([api('/api/appointments'),api('/api/members')]);
  if(state.user?.role==='admin'){
    [state.audit,state.employees]=await Promise.all([api('/api/audit'),api('/api/admin/employees')]);
  } else {state.audit=[];state.employees=[];}
  const sess=await api('/api/sessions/'+encodeURIComponent(state.user.username));
  state.memory={...sess.memory,user:state.user?.full_name};state.messages=sess.messages||[];
  renderAll();
}
let authMode='login';
function openAuth(mode='login'){
  $('authBackdrop').classList.remove('hidden');
  showAuthMode(mode);
}
function closeAuth(){$('authBackdrop').classList.add('hidden')}
function showAuthMode(mode){
  authMode=mode;const signup=mode==='signup';
  $('loginForm').classList.toggle('hidden',signup);$('registerForm').classList.toggle('hidden',!signup);
  $('authEyebrow').textContent=signup?'JOIN YOUR TEAM':'WELCOME BACK';
  $('authTitle').textContent=signup?'Create your account':'Sign in to your workspace';
  $('authDescription').textContent=signup?'Your first registered account becomes the workspace administrator; subsequent signups join as employees.':'Access appointments, team calendars and your scheduling assistant.';
  $('authSwitchText').textContent=signup?'Already registered?':'New to Schedulr?';
  $('authSwitchButton').textContent=signup?'Sign in':'Create an account';
  $('loginError').classList.add('hidden');$('registerError').classList.add('hidden');
  if(signup)request('/api/auth/setup-status').then(info=>{
    $('authDescription').textContent=info.first_admin_available?'Set up your workspace. Your first account will be its administrator.':'Join the shared workspace with a new employee account.';
  }).catch(()=>{});
}
async function doLogin(e){
  e.preventDefault();$('loginError').classList.add('hidden');
  try{
    const response=await request('/api/auth/login',{method:'POST',body:JSON.stringify({username:$('loginUsername').value.trim(),password:$('loginPassword').value})});
    state.token=response.token;sessionStorage.setItem('schedulr_token',state.token);state.user=response.user;
    setIdentity();await refresh();showDashboard();closeAuth();$('loginPassword').value='';
  }catch(err){state.token=null;state.user=null;sessionStorage.removeItem('schedulr_token');updateLandingSession();$('loginError').textContent=err.message;$('loginError').classList.remove('hidden');}
}
async function doRegister(e){
  e.preventDefault();$('registerError').classList.add('hidden');const btn=$('registerButton');btn.disabled=true;
  try{
    const payload={full_name:$('registerName').value.trim(),username:$('registerUsername').value.trim(),department:$('registerDepartment').value.trim(),email:$('registerEmail').value.trim(),password:$('registerPassword').value,role:'employee'};
    await request('/api/auth/register',{method:'POST',body:JSON.stringify(payload)});
    $('loginUsername').value=payload.username;$('loginPassword').value=payload.password;
    $('registerPassword').value='';showAuthMode('login');
    await doLogin({preventDefault(){}});
  }catch(err){$('registerError').textContent=err.message;$('registerError').classList.remove('hidden')}
  finally{btn.disabled=false}
}
function setIdentity(){
  if(!state.user)return;
  const admin=state.user.role==='admin';document.body.classList.toggle('employee-mode',!admin);
  $('sideUser').textContent=state.user.full_name;$('sideRole').textContent=admin?'Workspace administrator':'Employee · '+(state.user.department||'Team');
  $('sideAvatar').textContent=$('topAvatar').textContent=state.user.full_name.charAt(0).toUpperCase();
  $('pageTitle').textContent='Welcome back, '+state.user.full_name+' 👋';
  if(!admin && !['workspace','appointments','assistant','memory'].includes(state.page))showPage('workspace');
}
async function restoreLogin(){
  showLanding();
  if(!state.token)return;
  try{state.user=await request('/api/auth/me');setIdentity();updateLandingSession();}
  catch(err){state.token=null;state.user=null;sessionStorage.removeItem('schedulr_token');updateLandingSession();}
}
async function logout(){closeProfile();try{await request('/api/auth/logout',{method:'POST'})}catch{}
  sessionStorage.removeItem('schedulr_token');state.token=null;state.user=null;
  state.appointments=[];state.members=[];state.audit=[];state.employees=[];state.messages=[];state.steps=[];state.memory={};state.page='workspace';
  $('loginPassword').value='';showLanding();
}
function renderAll(){renderCalendar();renderMetrics();renderNextUp();renderAudit();renderMemory();if(state.page!=='workspace')renderDetail()}
function activeMeetings(){return state.appointments.filter(x=>x.status==='scheduled')}
function renderMetrics(){const today=new Date();$('metricTotal').textContent=activeMeetings().filter(a=>localDate(a.starts_at)>=new Date(today.getFullYear(),today.getMonth(),today.getDate())).length;$('metricToday').textContent=activeMeetings().filter(a=>sameDay(localDate(a.starts_at),today)).length;$('metricMembers').textContent=state.members.length}
function renderNextUp(){let future=activeMeetings().filter(a=>new Date(a.starts_at)>=new Date()).sort((a,b)=>new Date(a.starts_at)-new Date(b.starts_at)).slice(0,4);$('nextUpList').innerHTML=future.length?future.map(a=>`<div class="upcoming-item" data-event="${escapeHtml(a.id)}"><i></i><div><b>${escapeHtml(a.title)}</b><p>${fmt(localDate(a.starts_at),{weekday:'short',day:'numeric',month:'short'})} · ${shortTime(localDate(a.starts_at))} – ${shortTime(new Date(+localDate(a.starts_at)+a.duration_minutes*60000))}<br>${escapeHtml(a.members.join(', '))}</p></div></div>`).join(''):'<div class="empty">Nothing coming up. Enjoy the breathing room.</div>'}
function renderAudit(){const last=state.audit.slice(0,4);$('auditPreview').innerHTML=last.length?last.map(a=>`<div>${escapeHtml(a.event_type)} · ${shortTime(new Date(a.created_at))}</div>`).join(''):'<div>No recorded activity yet</div>'}
function renderMemory(){let m=state.memory;$('memoryPreview').innerHTML=`<div><span>User</span>${escapeHtml(m.user||'Sudhama')}</div><div><span>Timezone</span>${escapeHtml(m.timezone||'Asia/Kolkata')}</div><div><span>Duration</span>${escapeHtml(m.preferred_duration||30)} minutes</div><div><span>Last action</span>${escapeHtml(m.last_intent||'No action yet')}</div>`}
function renderCalendar(){let d=state.date;$('currentDate').textContent=state.view==='month'?fmt(d,{month:'long',year:'numeric'}):state.view==='week'?`${fmt(startOfWeek(d),{day:'numeric',month:'short'})} – ${fmt(new Date(+startOfWeek(d)+6*86400000),{day:'numeric',month:'short'})}`:fmt(d,{weekday:'short',day:'numeric',month:'short',year:'numeric'});document.querySelectorAll('#viewSwitch button').forEach(b=>b.classList.toggle('selected',b.dataset.view===state.view));if(state.view==='day')renderDay();else if(state.view==='week')renderWeek();else renderMonth()}
function eventClass(a){let t=a.title.toLowerCase();return t.includes('design')?'active':t.includes('client')||t.includes('focus')?'lilac':t.includes('api')||t.includes('engineering')?'blue':''}
function eventChip(a){const dt=new Date(a.starts_at);return `<button class="event-chip ${eventClass(a)}" data-event="${escapeHtml(a.id)}" title="Open ${escapeHtml(a.title)}"><b>${escapeHtml(a.title)}</b><small>${shortTime(dt)} · ${a.duration_minutes}m</small></button>`}
function renderDay(){
  const container=$('calendarPane');
  const todayMeetings=activeMeetings().filter(a=>sameDay(localDate(a.starts_at),state.date));
  const people=[...new Set(todayMeetings.flatMap(a=>a.members))].sort((a,b)=>a.localeCompare(b));
  const columns=[...people, ...(todayMeetings.some(a=>!a.members.length)||!people.length?[null]:[])];
  const grid=document.createElement('div'); grid.className='day-board';
  grid.style.gridTemplateColumns=`64px repeat(${columns.length}, minmax(120px, 1fr))`;
  grid.style.minWidth=`${64+columns.length*120}px`;
  grid.innerHTML='<div class="day-head"></div>'+columns.map((name,i)=>`<div class="day-head"><span class="person-badge ${['','lilac','blue','rose'][i%4]}">${escapeHtml((name||'U')[0])}</span>${escapeHtml(name||'Unassigned')}</div>`).join('');
  for(const hour of hours){
    const time=document.createElement('div');time.className='day-time';time.textContent=displayTime(hour);grid.appendChild(time);
    for(const person of columns){
      const cell=document.createElement('div');cell.className='day-cell';cell.dataset.hour=hour;
      if(person)cell.dataset.person=person;
      cell.innerHTML=todayMeetings.filter(a=>(person?a.members.includes(person):!a.members.length)&&Math.floor(mins(localDate(a.starts_at))/60)===hour).map(eventChip).join('');
      grid.appendChild(cell);
    }
  }
  container.replaceChildren(grid);
}
function renderWeek(){const mon=startOfWeek(state.date),grid=document.createElement('div');grid.className='week-calendar';grid.innerHTML='<div class="week-day">GMT+5:30</div>'+Array.from({length:7},(_,i)=>{let d=new Date(mon);d.setDate(mon.getDate()+i);return `<div class="week-day">${fmt(d,{weekday:'short'})}<br>${fmt(d,{day:'numeric',month:'short'})}</div>`}).join('');for(let hour of hours){let t=document.createElement('div');t.className='day-time';t.textContent=displayTime(hour);grid.appendChild(t);for(let i=0;i<7;i++){let d=new Date(mon);d.setDate(mon.getDate()+i);let c=document.createElement('div');c.className='week-cell';c.dataset.date=dateKey(d);c.dataset.hour=hour;c.innerHTML=activeMeetings().filter(a=>sameDay(localDate(a.starts_at),d)&&Math.floor(mins(localDate(a.starts_at))/60)===hour).map(eventChip).join('');grid.appendChild(c)}}$('calendarPane').replaceChildren(grid)}
function renderMonth(){let first=new Date(state.date.getFullYear(),state.date.getMonth(),1),start=startOfWeek(first),grid=document.createElement('div');grid.className='month-calendar';grid.innerHTML=['Mon','Tue','Wed','Thu','Fri','Sat','Sun'].map(day=>`<div class="month-weekday">${day}</div>`).join('');for(let i=0;i<42;i++){let d=new Date(start);d.setDate(start.getDate()+i);let c=document.createElement('div');c.className='month-day'+(d.getMonth()!==state.date.getMonth()?' muted':'')+(sameDay(d,new Date())?' today':'');c.dataset.date=dateKey(d);const meetings=activeMeetings().filter(a=>sameDay(localDate(a.starts_at),d));c.innerHTML=`<b>${d.getDate()}</b>`+meetings.slice(0,3).map(eventChip).join('')+(meetings.length>3?`<small>+${meetings.length-3} more</small>`:'');grid.appendChild(c)}$('calendarPane').replaceChildren(grid)}
function showPage(page){if(state.user?.role!=='admin' && !['workspace','appointments','assistant','memory'].includes(page))return;state.page=page;document.querySelectorAll('.nav').forEach(n=>n.classList.toggle('active',n.dataset.page===page));$('workspaceView').classList.toggle('hidden',page!=='workspace');$('detailView').classList.toggle('hidden',page==='workspace');let labels={workspace:['YOUR WORKSPACE / OVERVIEW','Welcome back, '+(state.user?.full_name||'Sudhama')+' 👋','A clearer way to manage your day, your team and your time.'],appointments:['WORKSPACE / SCHEDULE','Appointments','Your meetings, attendees and upcoming sessions.'],assistant:['AGENT / CONVERSATIONS','AI Assistant','Ask for scheduling actions in plain language.'],tools:['AGENT / EXECUTION','Agents & tools','Validated scheduling operations and the agent runtime.'],mcp:['DEVELOPERS / MCP','Connections','Check the API, database and MCP server.'],api:['DEVELOPERS / REST','API & developers','Well-defined endpoints for your applications.'],memory:['WORKSPACE / CONTEXT','Session memory','Persistent context that improves multi-turn interactions.'],audit:['OPERATIONS / ACTIVITY','Audit logs','A transparent record of every scheduling operation.'],employees:['ADMINISTRATION / PEOPLE','Employee directory','Manage company accounts, departments and access.']};let l=labels[page]||labels.workspace;$('pageEyebrow').textContent=l[0];$('pageTitle').textContent=l[1];$('pageSubtitle').textContent=l[2];renderDetail();window.scrollTo(0,0)}
function renderDetail(){if(state.page==='workspace')return;const el=$('detailContent');$('detailNew').classList.toggle('hidden',!['appointments','assistant'].includes(state.page));let content='';if(state.page==='appointments'){content=`<section class="card detail-card"><h3>All appointments <span class="tag">${state.appointments.length} records</span></h3><div class="table-wrap"><table class="data-table"><thead><tr><th>Appointment</th><th>Date & time</th><th>Duration</th><th>Attendees</th><th>Status</th><th>Action</th></tr></thead><tbody>${[...state.appointments].sort((a,b)=>new Date(a.starts_at)-new Date(b.starts_at)).map(a=>`<tr><td><b>${escapeHtml(a.title)}</b></td><td>${fmt(localDate(a.starts_at),{weekday:'short',day:'numeric',month:'short'})}<br>${shortTime(localDate(a.starts_at))}</td><td>${a.duration_minutes} min</td><td>${escapeHtml(a.members.join(', '))}</td><td><span class="${a.status==='cancelled'?'badge-cancel':'badge-ok'}">${escapeHtml(a.status)}</span></td><td><button data-event="${escapeHtml(a.id)}">Open ↗</button></td></tr>`).join('')}</tbody></table></div></section>`}
else if(state.page==='assistant'){content=`<section class="card detail-card"><h3>Conversation with Schedulr <span class="tag">Session: ${escapeHtml(state.user?.username||"unknown")}</span></h3><p>Your instructions are interpreted into validated scheduling operations. Ambiguous requests are returned for clarification rather than guessed.</p><div id="detailChat" class="detail-chat">${(state.messages.length?[...state.messages].reverse():[{role:'assistant',message:'Hello. Try “Book a client meeting tomorrow at 3 PM” or “Cancel Design Review”.'}]).map(m=>`<div class="chat-bubble ${m.role==='user'?'mine':'agent'}">${escapeHtml(m.message)}</div>`).join('')}</div><form class="large-input" id="detailAgentForm"><input id="detailAgentInput" placeholder="Write a scheduling instruction…" required><button>Send ↗</button></form></section>`}
else if(state.page==='tools'){content=`<section class="card detail-card"><h3>Agent execution model</h3><div class="tool-grid">${[['01','Interpret','Parse user intent and extract meeting details'],['02','Select','Choose an internal scheduling operation; MCP server is a separate interface'],['03','Validate','Validate typed parameters; block unsafe database commands'],['04','Execute','Use the shared, parameterized scheduling service'],['05','Persist','Update session context and audit event'],['06','Respond','Return the action result or request clarification']].map(x=>`<div class="tool-card"><span class="tag">STEP ${x[0]}</span><b>${x[1]}</b><p>${x[2]}</p></div>`).join('')}</div></section><section class="card detail-card"><h3>Last execution steps</h3>${state.steps.length?state.steps.map(s=>`<div class="keyvalue"><b>${escapeHtml(s.step)}</b><span>${escapeHtml(s.detail)}</span></div>`).join(''):'<p>No instructions executed during this session.</p>'}</section>`}
else if(state.page==='mcp'){content=`<section class="card detail-card"><h3>Connection status</h3><p id="connectionReport" role="status">Checking connections…</p><button class="subtle" id="checkConnections">Check again</button></section>`}
else if(state.page==='api'){content=`<section class="card detail-card"><h3>REST interface</h3><p>All write operations validate inputs and use parameterized SQL. Interactive OpenAPI documentation is available when the backend is running.</p><div class="table-wrap"><table class="data-table"><thead><tr><th>Method</th><th>Route</th><th>Purpose</th></tr></thead><tbody>${[['GET','/api/appointments','List meetings'],['POST','/api/appointments','Book a meeting'],['PATCH','/api/appointments/{id}','Reschedule / edit'],['DELETE','/api/appointments/{id}','Cancel meeting'],['POST','/api/appointments/{id}/members','Manage meeting members'],['GET','/api/members','List members'],['POST','/api/agent/execute','Execute agent instruction'],['GET','/api/audit','Inspect immutable audit events'],['GET','/api/sessions/{id}','Read persistent context']].map(([m,p,d])=>`<tr><td><span class="tag">${m}</span></td><td><code>${p}</code></td><td>${d}</td></tr>`).join('')}</tbody></table></div><p><a href="/docs" target="_blank" rel="noreferrer" class="text-button">Open interactive API docs ↗</a></p><pre class="code">curl -X POST http://localhost:8000/api/agent/execute \\\n  -H 'Content-Type: application/json' \\\n  -d '{"text":"Book a demo tomorrow at 3 PM", "session_id":"sudhama"}'</pre></section>`}
else if(state.page==='memory'){content=`<section class="card detail-card"><h3>Conversation state <span class="tag">${state.backend?'Database persisted':'Backend unavailable'}</span></h3><p>These settings are retained between agent turns and support follow-up requests.</p><pre class="code">${escapeHtml(JSON.stringify(state.memory,null,2))}</pre><h3>Recent messages</h3>${state.messages.length?state.messages.map(m=>`<div class="keyvalue"><span>${escapeHtml(m.role)}</span><b>${escapeHtml(m.message)}</b></div>`).join(''):'<p>No conversation recorded.</p>'}</section>`}
else if(state.page==='employees'){
  content=`<section class="card detail-card"><div class="employee-heading"><div><h3>Company employees <span class="tag">${state.employees.length} accounts</span></h3><p>Administrator-only user directory. Meeting attendees and login accounts are separate records.</p></div></div><div class="table-wrap"><table class="data-table"><thead><tr><th>Name</th><th>Username</th><th>Department</th><th>Role</th><th>Status</th><th>Manage</th></tr></thead><tbody>${state.employees.map(u=>`<tr><td><b>${escapeHtml(u.full_name)}</b><br><small>${escapeHtml(u.email||'—')}</small></td><td>${escapeHtml(u.username)}</td><td>${escapeHtml(u.department||'—')}</td><td>${escapeHtml(u.role)}</td><td><span class="${u.active?'badge-ok':'badge-cancel'}">${u.active?'Active':'Disabled'}</span></td><td>${u.id!==state.user.id?`<button data-user-toggle="${escapeHtml(u.id)}" data-user-active="${u.active?'0':'1'}">${u.active?'Disable':'Enable'}</button>`:'Current account'}</td></tr>`).join('')}</tbody></table></div></section>
  <section class="card detail-card"><h3>Add employee account</h3><p>Only admins can create new login accounts. Share initial passwords privately and change them before production use.</p><form id="employeeCreateForm" class="employee-form"><label>Full name<input name="full_name" placeholder="Enter employee full name" required minlength="2"></label><label>Username<input name="username" placeholder="Assign an employee username" required minlength="3"></label><label>Email<input name="email" type="email" placeholder="Enter employee work email"></label><label>Department<input name="department" value="Engineering" required></label><label>Account type<select name="role"><option value="employee">Employee</option><option value="admin">Administrator</option></select></label><label>Initial password<input name="password" type="password" minlength="8" required></label><button class="new-button">Create account</button></form></section>`;
}
else if(state.page==='audit'){content=`<section class="card detail-card"><h3>Recorded events</h3><div class="table-wrap"><table class="data-table"><thead><tr><th>Timestamp</th><th>Action</th><th>Payload</th></tr></thead><tbody>${state.audit.map(a=>`<tr><td>${fmt(new Date(a.created_at),{dateStyle:'medium',timeStyle:'short'})}</td><td><b>${escapeHtml(a.event_type)}</b></td><td><code>${escapeHtml(JSON.stringify(a.details))}</code></td></tr>`).join('')}</tbody></table></div></section>`}el.innerHTML=content;
if(state.page==='mcp'){
  const report=$('connectionReport'),button=$('checkConnections');
  async function check(){
    button.disabled=true;
    report.textContent='Checking connections…';
    try {
      const result=await api('/api/admin/connections');
      report.textContent=['REST API: Connected','Database: '+result.database,'MCP: '+result.mcp,...(result.tools.length?['Available tools: '+result.tools.join(', ')]:[]),'Checked at '+new Date().toLocaleTimeString()].join('\n');
    } catch(error){ report.textContent='API check failed: '+error.message+'. Database and MCP status unknown.'; }
    finally { button.disabled=false; }
  }
  report.style.whiteSpace='pre-line';button.onclick=check;check();
}}
function showModal(appointment=null,date=null,hour=10){state.selected=appointment;$('modalWrap').classList.remove('hidden');$('modalTitle').textContent=appointment?'Edit appointment':'New appointment';$('deleteAppointment').classList.toggle('hidden',!appointment||appointment.status==='cancelled');$('saveAppointment').disabled=appointment?.status==='cancelled';$('formError').classList.add('hidden');$('appointmentId').value=appointment?.id||'';$('formTitle').value=appointment?.title||'';const d=appointment?new Date(appointment.starts_at):date||state.date;$('formDate').value=dateKey(d);$('formTime').value=appointment?`${String(d.getHours()).padStart(2,'0')}:${String(d.getMinutes()).padStart(2,'0')}`:`${String(hour).padStart(2,'0')}:00`;$('formDuration').value=appointment?.duration_minutes||30;$('formMembers').value=appointment?.members?.join(', ')||'';$('formDescription').value=appointment?.description||'';$('formTitle').focus()}
function closeModal(){$('modalWrap').classList.add('hidden')}
async function saveAppointment(ev){ev.preventDefault();const button=$('saveAppointment');button.disabled=true;$('formError').classList.add('hidden');let when=new Date(`${$('formDate').value}T${$('formTime').value}:00`);let payload={title:$('formTitle').value.trim(),starts_at:when.toISOString(),duration_minutes:Number($('formDuration').value),members:$('formMembers').value.split(',').map(s=>s.trim()).filter(Boolean),description:$('formDescription').value};const id=$('appointmentId').value;try{let updated;if(id){updated=await api(`/api/appointments/${encodeURIComponent(id)}`,{method:'PATCH',body:JSON.stringify({title:payload.title,starts_at:payload.starts_at,duration_minutes:payload.duration_minutes,description:payload.description,members:payload.members})});toast('Appointment updated successfully')}else{updated=await api('/api/appointments',{method:'POST',body:JSON.stringify(payload)});toast('Appointment scheduled successfully')}closeModal();state.date=new Date(updated.starts_at);await refreshData()}catch(err){$('formError').textContent=err.message;$('formError').classList.remove('hidden')}finally{button.disabled=false}}
async function deleteAppointment(){if(!state.selected||!confirm(`Cancel “${state.selected.title}”?`))return;try{await api(`/api/appointments/${encodeURIComponent(state.selected.id)}`,{method:'DELETE'});closeModal();await refreshData();toast('Appointment cancelled')}catch(err){toast(err.message)}}
function appendChat(user,reply){const f=$('chatFeed');let u=document.createElement('div');u.className='chat-bubble mine';u.textContent=user;let r=document.createElement('div');r.className='chat-response';let icon=document.createElement('span');icon.className='agent-avatar';icon.textContent='✧';let msg=document.createElement('div');msg.textContent=reply;r.append(icon,msg);f.append(u,r);f.scrollTop=f.scrollHeight}
async function runAgent(message){message=message.trim();if(!message)return;const send=$('runCommand');send.disabled=true;$('resultTitle').textContent='Executing request…';$('resultMessage').textContent='Interpreting intent and applying service guardrails.';try{const result=await api('/api/agent/execute',{method:'POST',body:JSON.stringify({text:message,session_id:state.user?.username||'sudhama'})});$('resultTitle').textContent=result.status==='success'?'Request executed successfully':'A little more information is needed';$('resultMessage').textContent=result.message;$('selectedTool').textContent=result.selected_tool;$('executionStatus').textContent=result.status==='success'?'✓ Success':'Needs clarification';$('executionMembers').textContent=result.appointment?.members?.join(', ')||(state.user?.full_name||'Sudhama')+' · Asia/Kolkata';$('executionAppointment').textContent=result.appointment?.title||'—';$('resultTime').textContent=shortTime(new Date());state.steps=result.steps||[];state.memory=result.memory||state.memory;$('stepCount').textContent=`${state.steps.length} steps`;$('reasoningSteps').innerHTML=state.steps.map((s,i)=>`<li><span>${i+1}</span><div><b>${escapeHtml(s.step)}</b><small>${escapeHtml(s.detail)}</small></div></li>`).join('');appendChat(message,result.message);await refreshData();toast(result.message)}catch(err){$('resultTitle').textContent='Request not completed';$('resultMessage').textContent=err.message;$('executionStatus').textContent='Blocked or failed';toast(err.message)}finally{send.disabled=false}}
// Navigation, calendar interactions and keyboard affordances.
$('navigation').addEventListener('click',e=>{const btn=e.target.closest('[data-page]');if(btn)showPage(btn.dataset.page)});document.addEventListener('click',e=>{const go=e.target.closest('[data-goto]');if(go)showPage(go.dataset.goto);const event=e.target.closest('[data-event]');if(event){const a=state.appointments.find(x=>x.id===event.dataset.event);if(a)showModal(a);return}const cell=e.target.closest('.day-cell,.week-cell,.month-day');if(cell){let d=cell.dataset.date?new Date(`${cell.dataset.date}T12:00:00`):new Date(state.date);if(cell.classList.contains('month-day')){state.date=d;state.view='day';renderCalendar()}else showModal(null,d,Number(cell.dataset.hour)||10)}});
$('viewSwitch').addEventListener('click',e=>{let b=e.target.closest('[data-view]');if(b){state.view=b.dataset.view;renderCalendar()}});$('todayButton').onclick=()=>{state.date=new Date();renderCalendar()};$('previousDate').onclick=()=>{let d=new Date(state.date);if(state.view==='month')d.setMonth(d.getMonth()-1);else d.setDate(d.getDate()-(state.view==='week'?7:1));state.date=d;renderCalendar()};$('nextDate').onclick=()=>{let d=new Date(state.date);if(state.view==='month')d.setMonth(d.getMonth()+1);else d.setDate(d.getDate()+(state.view==='week'?7:1));state.date=d;renderCalendar()};$('currentDate').onclick=()=>{$('todayButton').click()};$('newAppointment').onclick=()=>showModal();$('detailNew').onclick=()=>showModal();$('seeAppointments').onclick=()=>showPage('appointments');$('modalClose').onclick=closeModal;$('cancelModal').onclick=closeModal;$('deleteAppointment').onclick=deleteAppointment;$('appointmentForm').onsubmit=saveAppointment;$('modalWrap').addEventListener('click',e=>{if(e.target===$('modalWrap'))closeModal()});document.addEventListener('keydown',e=>{if(e.key==='Escape')closeModal()});$('runCommand').onclick=()=>runAgent($('commandInput').value);$('commandInput').onkeydown=e=>{if(e.key==='Enter')runAgent(e.target.value)};$('chatSend').onclick=()=>{let v=$('chatInput').value;$('chatInput').value='';$('commandInput').value=v;runAgent(v)};$('chatInput').onkeydown=e=>{if(e.key==='Enter'){$('chatSend').click()}};$('refreshButton').onclick=()=>refresh().then(()=>toast('Workspace refreshed')).catch(e=>toast(e.message));$('detailContent').addEventListener('submit',async e=>{if(e.target.id==='employeeCreateForm'){e.preventDefault();try{const data=Object.fromEntries(new FormData(e.target));await api('/api/admin/employees',{method:'POST',body:JSON.stringify(data)});await refreshData();toast('Employee account created')}catch(err){toast(err.message)}return;}if(e.target.id==='detailAgentForm'){e.preventDefault();let input=$('detailAgentInput'),text=input.value;input.value='';$('commandInput').value=text;await runAgent(text);renderDetail()}});
$('loginForm').addEventListener('submit',doLogin);
$('registerForm').addEventListener('submit',doRegister);
$('authSwitchButton').addEventListener('click',()=>showAuthMode(authMode==='login'?'signup':'login'));
$('authClose').addEventListener('click',closeAuth);
$('authBackdrop').addEventListener('click',e=>{if(e.target===$('authBackdrop'))closeAuth()});
$('topSignIn').addEventListener('click',()=>openAuth('login'));
$('topGetStarted').addEventListener('click',()=>openAuth('signup'));
$('heroGetStarted').addEventListener('click',()=>openAuth('signup'));
$('heroSignIn').addEventListener('click',()=>openAuth('login'));
$('homeLink').addEventListener('click',e=>{e.preventDefault();closeAuth()});
$('logoutButton').addEventListener('click',logout);
$('detailContent').addEventListener('click',async e=>{let button=e.target.closest('[data-user-toggle]');if(!button)return;try{await api('/api/admin/employees/'+encodeURIComponent(button.dataset.userToggle),{method:'PATCH',body:JSON.stringify({active:button.dataset.userActive==='1'})});await refreshData();toast('Employee status updated')}catch(err){toast(err.message)}});

// Public entry is always the first page, even when an existing session remains valid.
function updateLandingSession(){
  const signedIn=Boolean(state.user && state.token);
  $('landingContinue').classList.toggle('hidden',!signedIn);
  $('landingSignOut').classList.toggle('hidden',!signedIn);
  $('heroSignIn').classList.toggle('hidden',signedIn);
  $('heroGetStarted').classList.toggle('hidden',signedIn);
  $('heroContinue').classList.toggle('hidden',!signedIn);
  $('bottomStart').textContent=signedIn?'Continue to workspace →':'Get started →';
  $('topSignIn').classList.toggle('hidden',signedIn);
  $('topGetStarted').classList.toggle('hidden',signedIn);
}
function showLanding(){
  closeProfile();closeAuth();$('appShell').hidden=true;$('appShell').classList.add('hidden');$('loginScreen').classList.remove('hidden');
  updateLandingSession();window.scrollTo({top:0,behavior:'instant'});
}
function showDashboard(){
  if(!state.user || !state.token){showLanding();openAuth('login');return;}
  $('loginScreen').classList.add('hidden');$('appShell').hidden=false;$('appShell').classList.remove('hidden');showPage('workspace');
  updateLandingSession();window.scrollTo({top:0,behavior:'instant'});
}
$('landingContinue').addEventListener('click',async()=>{try{await refresh();showDashboard();}catch(err){toast(err.message);}});
$('landingSignOut').addEventListener('click',logout);
$('viewLandingButton').addEventListener('click',showLanding);
$('topLogoutButton').addEventListener('click',logout);
// Illustrative only: selecting stages never changes the real schedule.
const journeyStages=[
  {kicker:'INPUT / EXAMPLE REQUEST',title:'“Book a team sync tomorrow at 10 AM.”',copy:'Use the appointment form or the rule-based assistant to submit a supported scheduling request.',code:'request: book appointment\nmeeting: team sync\ntime: tomorrow, 10 AM'},
  {kicker:'PROCESS / SCHEDULING SERVICE',title:'From language to a validated operation.',copy:'The backend identifies the supported action, checks the input and authorization, and uses parameterized database operations. MCP tools expose shared scheduling functions separately.',code:'intent: book_appointment\nvalidate: time + input + authorization\nexecute: scheduling service'},
  {kicker:'OUTPUT / SHARED WORKSPACE',title:'The new appointment, in one place.',copy:'A successful operation updates the shared calendar, records activity, and retains relevant session context. This preview does not send calendar invitations.',code:'appointment: team sync\ncalendar: updated if successful\ncontext + audit: recorded'}
];
document.querySelectorAll('.journey-step').forEach(button=>button.addEventListener('click',()=>{
  const stage=journeyStages[Number(button.dataset.stage)];if(!stage)return;
  button.closest('.journey-track').dataset.progress=button.dataset.stage;
  document.querySelectorAll('.journey-step').forEach(other=>{const active=other===button;other.classList.toggle('active',active);other.setAttribute('aria-pressed',String(active));});
  $('journey-kicker').textContent=stage.kicker;$('journey-title').textContent=stage.title;$('journey-copy').textContent=stage.copy;$('journey-code').textContent=stage.code;
}));

const previewContent={calendar:{mode:'Week',heading:'Your week, in view.',message:'Move the product review to 4 PM.'},assistant:{mode:'Assistant',heading:'Schedule with a request.',message:'Book a team sync tomorrow at 10 AM.'},context:{mode:'Context',heading:'Keep your team in sync.',message:'Show my upcoming appointments.'}};
document.querySelectorAll('.preview-choice').forEach(button=>button.addEventListener('click',()=>{
 const key=button.dataset.preview, data=previewContent[key]; if(!data)return;
 document.querySelectorAll('.preview-choice').forEach(other=>{other.classList.toggle('active',other===button);other.setAttribute('aria-pressed',String(other===button));});
 document.querySelector('.mk-demo').dataset.preview=key;
 $('previewMode').textContent=data.mode;document.querySelector('.mk-cal-head h3').textContent=data.heading;document.querySelector('.mk-assistant p').textContent=data.message;
}));
$('heroContinue').onclick=()=>$('landingContinue').click();
$('bottomStart').onclick=()=>state.user&&state.token?$('landingContinue').click():openAuth('signup');
// Profile details are supplied by the signed-in account, not demo data.
function renderProfile(){
  const user=state.user;if(!user)return;
  $('profileInitial').textContent=user.full_name.charAt(0).toUpperCase();
  $('profileTitle').textContent=user.full_name;
  $('profileRole').textContent=user.role==='admin'?'Workspace administrator':'Employee';
  $('profileUsername').textContent=user.username;
  $('profileEmail').textContent=user.email||'Not provided';
  $('profileDepartment').textContent=user.department||'Not provided';
  $('profilePosition').textContent=user.job_title||'Not set';
  $('profileJobTitle').value=user.job_title||'';
}
function closeProfile(){if($('profileDialog').open)$('profileDialog').close()}
function openProfile(){if(!state.user||!state.token)return;renderProfile();$('profileError').classList.add('hidden');if(!$('profileDialog').open)$('profileDialog').showModal()}
$('topAvatar').addEventListener('click',openProfile);
$('sideAvatar').addEventListener('click',openProfile);
$('profileClose').addEventListener('click',closeProfile);
$('profileDialog').addEventListener('click',event=>{if(event.target===$('profileDialog')){const r=$('profileDialog').getBoundingClientRect();if(event.clientX<r.left||event.clientX>r.right||event.clientY<r.top||event.clientY>r.bottom)closeProfile()}});
$('profileForm').addEventListener('submit',async event=>{
  event.preventDefault();if(!state.user)return;
  const account=state.user.id,token=state.token;const button=$('profileSave');button.disabled=true;$('profileError').classList.add('hidden');
  try{const updated=await api('/api/auth/me',{method:'PATCH',body:JSON.stringify({job_title:$('profileJobTitle').value.trim()})});if(state.user?.id!==account||state.token!==token)return;state.user=updated;renderProfile();toast('Company position saved');}
  catch(err){if(state.user?.id===account&&state.token===token){$('profileError').textContent=err.message;$('profileError').classList.remove('hidden');}}
  finally{button.disabled=false;}
});

restoreLogin();
