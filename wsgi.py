"""
Production WSGI Entry Point for AgriNova Smart Farm Care.
Use with gunicorn (Linux/Docker), waitress (Windows), or direct Flask WSGI.
"""

import os
import sys

BACKEND_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "backend")
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

from app import app as application  # noqa: E402

app = application

if __name__ == "__main__":
    host = os.environ.get("HOST", "0.0.0.0")
    port = int(os.environ.get("PORT", "5000"))
    try:
        from waitress import serve
        print(f"[AgriNova WSGI] Serving production server via Waitress on http://{host}:{port}")
        serve(application, host=host, port=port, threads=12, connection_limit=200, channel_timeout=120)
    except ImportError:
        from werkzeug.serving import make_server
        print(f"[AgriNova WSGI] Serving threaded Werkzeug WSGI server on http://{host}:{port}")
        server = make_server(host, port, application, threaded=True)
        server.serve_forever()
