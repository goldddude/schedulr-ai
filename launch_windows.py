"""Open the landing page only after this project's own server starts."""
import socket, subprocess, sys, time, webbrowser, urllib.request, urllib.error, json, os, secrets
from pathlib import Path
ROOT = Path(__file__).resolve().parent
HOST = '127.0.0.1'
LOGO_SHA = '8426e2b6f4ff3502cdae8c3e90e3c6adf56160befad44d8b8c7e09645a6ca2ff'
def main():
    for PORT in (8080, 8082, 8083, 8084):
        with socket.socket() as sock:
            try:
                sock.bind((HOST, PORT))
                break
            except OSError:
                print(f'Port {PORT} is occupied; trying a different port.')
    else:
        print('[ERROR] No free local port. Close earlier Schedulr servers.')
        return 1
    BASE = f'http://{HOST}:{PORT}'
    with socket.socket() as sock:
        sock.bind((HOST, 0))
        mcp_port = sock.getsockname()[1]
    child_env = os.environ.copy()
    child_env.update(MCP_PORT=str(mcp_port), MCP_HOST=HOST,
                     MCP_SERVICE_TOKEN=secrets.token_urlsafe(40),
                     MCP_URL=f'http://{HOST}:{mcp_port}/mcp')
    mcp_proc = subprocess.Popen([sys.executable, '-m', 'app.mcp_server'], cwd=ROOT/'backend', env=child_env)
    proc = None
    try:
        for _ in range(120):
            if mcp_proc.poll() is not None:
                print('[ERROR] MCP service failed to start.')
                return 1
            try:
                urllib.request.urlopen(f'http://{HOST}:{mcp_port}/mcp', timeout=1)
            except urllib.error.HTTPError as exc:
                if exc.code == 401: break
            except OSError: pass
            time.sleep(.5)
        else:
            print('[ERROR] MCP service readiness timed out.')
            return 1
        proc = subprocess.Popen([sys.executable, '-m', 'uvicorn', 'app.local_dev:app', '--host', HOST, '--port', str(PORT)], cwd=ROOT/'backend', env=child_env)
        for _ in range(120):
            if proc.poll() is not None: return proc.returncode or 1
            try:
                with urllib.request.urlopen(BASE+'/local-build', timeout=1) as response:
                    info = json.load(response)
                    if info.get('build') == 'studio-20261216-v5' and info.get('logo_sha256') == LOGO_SHA:
                        webbrowser.open(BASE+'/?entry=studio-20261216-v5', new=2)
                        print('Verified Schedulr V5 landing page: '+BASE+'/?entry=studio-20261216-v5', flush=True)
                        return proc.wait()
            except (OSError, ValueError): pass
            time.sleep(.5)
        print('[ERROR] Server readiness could not be verified. No browser was opened.')
        return 1
    except KeyboardInterrupt: return 0
    finally:
        for child in (proc, mcp_proc):
            if child is not None and child.poll() is None:
                child.terminate()
                try: child.wait(timeout=5)
                except subprocess.TimeoutExpired: child.kill(); child.wait()
if __name__ == '__main__': sys.exit(main())
