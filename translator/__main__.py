"""python -m translator  -> starts the web UI (default http://127.0.0.1:8765).

Set TRANSLATOR_HOST / TRANSLATOR_PORT to change where it listens. The app has no login:
keep the host at 127.0.0.1 and put an authenticating reverse proxy in front of it when
running on a server (see docs/DEPLOYMENT.md)."""
import os

import uvicorn

if __name__ == "__main__":
    host = os.environ.get("TRANSLATOR_HOST", "127.0.0.1")
    port = int(os.environ.get("TRANSLATOR_PORT", "8765"))
    if host not in ("127.0.0.1", "localhost", "::1"):
        print(f"WARNING: listening on {host}. This app has no login; anyone who can reach "
              "this address can use your API keys. Put it behind an authenticating proxy.")
    print(f"Persian Book Translator: http://{'127.0.0.1' if host in ('0.0.0.0', '::') else host}:{port}")
    uvicorn.run("translator.web.app:app", host=host, port=port, log_level="warning")
