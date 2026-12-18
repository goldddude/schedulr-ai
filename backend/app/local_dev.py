"""Single-origin local development launcher (SQLite + REST + UI, MCP separate)."""
from pathlib import Path
from hashlib import sha256
from fastapi.staticfiles import StaticFiles
from .main import app
FRONTEND=Path(__file__).resolve().parents[2]/'frontend'
@app.get('/local-build', include_in_schema=False)
def local_build():
    return {'build': 'studio-20261216-v5', 'logo_sha256': sha256((FRONTEND/'assets/schedulr-logo.webp').read_bytes()).hexdigest()}

@app.middleware('http')
async def prevent_stale_ui(request, call_next):
    response = await call_next(request)
    if request.url.path in ('/', '/index.html', '/app.js', '/styles.css', '/local-build') or request.url.path.startswith('/assets/'):
        response.headers['Cache-Control'] = 'no-store, max-age=0'
    return response

app.mount('/',StaticFiles(directory=str(FRONTEND),html=True),name='frontend')
