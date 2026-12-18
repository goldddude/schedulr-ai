# Schedulr AI

An appointment scheduling service with a REST API, an MCP server, and a rule-based scheduling assistant. The project includes a browser interface for managing meetings and inspecting service connections.

## Architecture

The FastAPI service provides authenticated REST endpoints and runs the assistant. When MCP is configured, the assistant selects and calls scheduling tools on the separate MCP server over Streamable HTTP. Both services use the same database. Conversation context, execution records, and audit events are persisted.

The MCP server exposes tools to book, cancel, and reschedule appointments, manage attendees, and list meetings. The API also provides account management and a read-only database summary for administrators.

## Run with Docker Compose

1. Copy `.env.example` to `.env` and set `DB_PASSWORD` and `MCP_SERVICE_TOKEN` to strong secrets.
2. Run `docker compose up --build`.
3. Open http://localhost:8080 and create the first account. It becomes the administrator.

The API documentation is available at http://localhost:8000/docs. The MCP endpoint is http://127.0.0.1:8001/mcp and requires a bearer token matching `MCP_SERVICE_TOKEN`.

## Run on Windows

Run `run_windows.bat`. Python 3.10 or later is required. The launcher installs dependencies, starts the API and MCP services, and opens the browser. The local installation uses SQLite. Docker uses a separate PostgreSQL database.

## Tests

```bash
cd backend
python -m pytest -q
```

The tests cover authentication, appointment operations, attendee management, conversation context, read-only reporting, and MCP calls over HTTP. They use a temporary SQLite database.

## Project structure

- `backend/app/main.py` — REST API, scheduling operations, authentication, and agent runtime
- `backend/app/mcp_server.py` — MCP tools and service authentication
- `backend/app/mcp_client.py` — MCP client used by the agent
- `backend/tests/` — integration and MCP transport tests
- `frontend/` — scheduling interface
- `docker-compose.yml` — PostgreSQL, API, MCP server, and frontend

## Current limitations

The assistant uses rule-based interpretation. Users share one calendar. Attendee names do not trigger email invitations, and external calendar integrations are not implemented. Public signup and the shared MCP service token are intended for demonstration use. Docker Compose is verified by the GitHub Actions workflow. Public deployment has not been verified. Public API and MCP URLs are not yet available.
