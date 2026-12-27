"""Configure and start the Saint web process or worker in a Render container."""

import os
import subprocess
import sys
import time
from urllib.error import URLError
from urllib.parse import quote
from urllib.request import urlopen


def database_url(user: str, password_key: str) -> str:
    password = quote(os.environ[password_key], safe="")
    hostport = os.environ["DATABASE_HOSTPORT"]
    return f"postgresql+asyncpg://{user}:{password}@{hostport}/saint"


def main() -> None:
    mode = sys.argv[1]
    env = os.environ
    env["DATABASE_URL"] = database_url("saint_app", "APP_DB_PASSWORD")
    env["DATABASE_ADMIN_URL"] = database_url("saint_owner", "POSTGRES_PASSWORD")

    if mode == "migrate":
        for attempt in range(45):
            result = subprocess.run(["alembic", "upgrade", "head"], check=False)
            if result.returncode == 0:
                return
            if attempt < 44:
                time.sleep(4)
        sys.exit(result.returncode)

    public_url = env.get("SAINT_PUBLIC_URL") or env["RENDER_EXTERNAL_URL"]
    for key in ("PANEL_URL", "PANEL_ORIGINS", "PUBLIC_WEBHOOK_BASE_URL"):
        env.setdefault(key, public_url)
    env.setdefault("META_REDIRECT_URI", f"{public_url}/instagram/callback")
    env.setdefault("META_FB_REDIRECT_URI", f"{public_url}/instagram/facebook/callback")
    env["APP_ENV"] = "production"
    env["EVOLUTION_BASE_URL"] = f"http://{env['EVOLUTION_HOSTPORT']}"
    # Render generates standard base64. Fernet expects the URL-safe alphabet.
    env["FERNET_KEY"] = env["FERNET_KEY"].replace("+", "-").replace("/", "_")

    if mode == "web":
        os.execlp(
            "uvicorn",
            "uvicorn",
            "app.main:app",
            "--host",
            "0.0.0.0",
            "--port",
            env.get("PORT", "10000"),
            "--proxy-headers",
            "--forwarded-allow-ips=*",
        )
    if mode == "worker":
        for attempt in range(150):
            try:
                with urlopen(f"{public_url}/health", timeout=4) as response:
                    if response.status == 200:
                        break
            except (URLError, TimeoutError):
                pass
            if attempt < 149:
                time.sleep(4)
        else:
            sys.exit("La API de Saint no está lista para iniciar el worker.")
        os.execlp("arq", "arq", "app.workers.ingest.WorkerSettings")
    sys.exit(f"Modo de Render no válido: {mode}")


if __name__ == "__main__":
    main()
