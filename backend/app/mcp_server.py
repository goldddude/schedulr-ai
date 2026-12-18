"""Authenticated MCP Streamable HTTP interface for scheduling operations."""
import hmac
import os
from datetime import datetime
from mcp.server.fastmcp import FastMCP
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import JSONResponse
from .main import AppointmentInput, AppointmentPatch, create_appointment, edit_appointment, cancel_appointment, invite_member, list_appointments

mcp = FastMCP('Schedulr AI', host='0.0.0.0', port=int(os.getenv('MCP_PORT', '8001')))

@mcp.tool()
def book_appointment(title: str, starts_at: str, duration_minutes: int = 30, members: list[str] | None = None) -> dict:
    """Book a meeting. starts_at must include a timezone offset."""
    return create_appointment(AppointmentInput(title=title, starts_at=datetime.fromisoformat(starts_at), duration_minutes=duration_minutes, members=members or []))

@mcp.tool()
def cancel_meeting(appointment_id: str) -> dict:
    """Cancel an appointment by ID."""
    return cancel_appointment(appointment_id)

@mcp.tool()
def reschedule_appointment(appointment_id: str, starts_at: str) -> dict:
    """Move an appointment to a timezone-aware datetime."""
    return edit_appointment(appointment_id, AppointmentPatch(starts_at=datetime.fromisoformat(starts_at)))

@mcp.tool()
def manage_meeting_members(appointment_id: str, name: str, action: str = 'add') -> dict:
    """Add or remove an attendee from an appointment."""
    if action == 'add':
        return invite_member(appointment_id, name)
    if action == 'remove':
        from .main import remove_member
        return remove_member(appointment_id, name)
    raise ValueError('action must be add or remove')

@mcp.tool()
def list_meetings() -> list[dict]:
    """Get the scheduling calendar."""
    return list_appointments()

class ServiceAuthentication(BaseHTTPMiddleware):
    async def dispatch(self, request, call_next):
        expected = os.getenv('MCP_SERVICE_TOKEN', '')
        supplied = request.headers.get('authorization', '')
        if not expected or not hmac.compare_digest(supplied, 'Bearer ' + expected):
            return JSONResponse({'detail': 'Invalid service credentials'}, status_code=401)
        return await call_next(request)

app = mcp.streamable_http_app()
app.add_middleware(ServiceAuthentication)

if __name__ == '__main__':
    import uvicorn
    from .main import init_db, seed
    init_db()
    seed()
    uvicorn.run(app, host=os.getenv('MCP_HOST', '127.0.0.1'), port=int(os.getenv('MCP_PORT', '8001')))
