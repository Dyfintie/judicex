"""Production entry point for one threaded Judicex instance."""

import os
from pathlib import Path

from judicex_memory_os.web_app import create_app

if not os.getenv("JUDICEX_SECRET_KEY", "").strip():
    raise RuntimeError("Set JUDICEX_SECRET_KEY before starting the public workspace.")
if not any(os.getenv(key, "").strip() for key in ("JUDICEX_LOCAL_PASSWORD", "JUDICEX_LOCAL_PASSWORD_HASH")):
    raise RuntimeError("Configure a lawyer workspace password before enabling public access.")

if os.getenv("JUDICEX_INTAKE_AGENT_KEY", "").strip() and not os.getenv("JUDICEX_INTAKE_AGENT_URL", "").strip():
    os.environ["JUDICEX_INTAKE_AGENT_URL"] = "https://generativelanguage.googleapis.com/v1beta/openai"
    os.environ.setdefault("JUDICEX_INTAKE_AGENT_MODEL", "gemini-3.8-flash")

db_path = Path(os.getenv("JUDICEX_DB", "/data/judicex.db"))
db_path.parent.mkdir(parents=True, exist_ok=True)
app = create_app(db_path=db_path, default_area="civil")
app.config.update(SESSION_COOKIE_SECURE=True, SESSION_COOKIE_SAMESITE="Lax")
