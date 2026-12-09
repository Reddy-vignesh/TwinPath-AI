"""Local verification server. Uses a fresh temporary database, never project .env."""
import os
from pathlib import Path
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def main():
    with tempfile.TemporaryDirectory(prefix="twin-verification-") as directory:
        os.chdir(directory)
        os.environ.update({
            "APP_ENV": "testing", "APP_DEBUG": "false", "ALLOW_SQLITE_FALLBACK": "false",
            "DATABASE_URL": "sqlite+aiosqlite:///" + (Path(directory) / "preview.db").as_posix(),
            "JWT_SECRET_KEY": "isolated-preview-only-secret-not-for-production",
            "CORS_ORIGINS": "http://127.0.0.1:5178,http://localhost:5178",
            "BREVO_API_KEY": "", "SMTP_USER": "", "SMTP_PASSWORD": "",
        })
        from alembic.config import Config
        from alembic import command
        config = Config(str(ROOT / "alembic.ini"))
        config.set_main_option("script_location", str(ROOT / "alembic"))
        command.upgrade(config, "head")
        import uvicorn
        uvicorn.run("app.main:app", host="127.0.0.1", port=8008)


if __name__ == "__main__":
    main()
