from pathlib import Path

from alembic.config import Config
from alembic.script import ScriptDirectory

import yaml


PROJECT_ROOT = Path(__file__).resolve().parents[1]


def test_compose_defines_migration_api_and_worker_services() -> None:
    with (PROJECT_ROOT / "compose.yaml").open("r", encoding="utf-8") as handle:
        compose = yaml.safe_load(handle)

    assert {"postgres", "redis", "qdrant", "rustfs", "migrate", "api", "worker"} <= set(
        compose["services"]
    )
    assert compose["services"]["api"]["ports"] == ["127.0.0.1:8000:8000"]
    assert compose["services"]["migrate"]["command"] == ["alembic", "upgrade", "head"]


def test_dockerfile_uses_python_312_and_application_entrypoint() -> None:
    dockerfile = (PROJECT_ROOT / "Dockerfile").read_text(encoding="utf-8")

    assert "FROM python:3.12-slim" in dockerfile
    assert '"app.main:app"' in dockerfile
    assert "COPY alembic /app/alembic" in dockerfile


def test_migrations_have_one_head_with_citation_and_platform_tables() -> None:
    config = Config()
    config.set_main_option(
        "script_location", str(Path(__file__).resolve().parents[1] / "alembic")
    )
    migrations = ScriptDirectory.from_config(config)
    assert len(migrations.get_heads()) == 1
    assert {"2f6a1c8d4b70", "e4f69db745e7"} <= {
        revision.revision for revision in migrations.walk_revisions()
    }
