"""Container/native server entry point: migrate once, then replace the process."""

import os
import subprocess
import sys

from app.config import get_settings


def main() -> None:
    settings = get_settings()
    port = int(os.environ.get("PORT", settings.uvicorn_port))
    if not 1 <= port <= 65535:
        raise ValueError("PORT must be between 1 and 65535")
    subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], check=True)
    os.execvp(  # noqa: S606 - fixed interpreter, no shell or user-supplied command
        sys.executable,
        [
            sys.executable,
            "-m",
            "gunicorn",
            "app.main:app",
            "--bind",
            f"0.0.0.0:{port}",
            "--workers",
            str(settings.uvicorn_workers),
            "--worker-class",
            "uvicorn.workers.UvicornWorker",
            "--timeout",
            "120",
            "--graceful-timeout",
            "30",
            "--access-logfile",
            "-",
            "--error-logfile",
            "-",
        ],
    )


if __name__ == "__main__":
    main()
