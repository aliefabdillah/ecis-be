import os
import secrets
import shutil
import socket
import subprocess
import tempfile
from pathlib import Path
from uuid import uuid4

import psycopg
import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from psycopg import sql
from sqlalchemy import create_engine
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.security import TokenVerifier
from app.main import create_app
from scripts.seed_data import seed

ROOT = Path(__file__).resolve().parents[1]
TEST_JWT_SECRET = "test-only-jwt-secret-that-is-at-least-32-bytes"


@pytest.fixture
def token():
    verifier = TokenVerifier(Settings(_env_file=None, auth_jwt_secret=TEST_JWT_SECRET))

    def build(subject="ecis-dev-admin"):
        return verifier.issue(subject)

    return build


def migration_config(url):
    config = Config(str(ROOT / "alembic.ini"))
    config.attributes["database_url"] = url
    return config


@pytest.fixture(scope="session")
def postgres_url():
    supplied = os.getenv("TEST_DATABASE_URL")
    if supplied:
        yield supplied
        return
    postgres_bin = os.getenv("PG_BIN")
    if not postgres_bin:
        found = shutil.which("initdb") or shutil.which("pg_config")
        if found:
            postgres_bin = str(Path(found).parent)
        elif os.name == "nt":
            candidates = sorted(Path("C:/Program Files/PostgreSQL").glob("*/bin/initdb.exe"))
            postgres_bin = str(candidates[-1].parent) if candidates else None
    if (
        not postgres_bin
        or not (Path(postgres_bin) / ("initdb.exe" if os.name == "nt" else "initdb")).exists()
    ):
        pytest.fail(
            "Set TEST_DATABASE_URL (CREATEDB permission) or PG_BIN for PostgreSQL integration tests"
        )
    parent = (
        Path(os.getenv("LOCALAPPDATA", tempfile.gettempdir())) / "Temp" / "opencode"
        if os.name == "nt"
        else Path(tempfile.gettempdir())
    )
    parent.mkdir(parents=True, exist_ok=True)
    temp = Path(tempfile.mkdtemp(prefix="ecis-pg-test-", dir=parent))
    data = temp / "data"
    password = secrets.token_hex(24)
    password_file = temp / "password"
    password_file.write_text(password, encoding="utf-8")
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    suffix = ".exe" if os.name == "nt" else ""
    initdb = str(Path(postgres_bin) / f"initdb{suffix}")
    pg_ctl = str(Path(postgres_bin) / f"pg_ctl{suffix}")
    subprocess.run(
        [
            initdb,
            "-D",
            str(data),
            "-U",
            "ecis_test",
            "--pwfile",
            str(password_file),
            "--auth=scram-sha-256",
            "--encoding=UTF8",
            "--locale=C",
        ],
        check=True,
        capture_output=True,
    )
    started = False
    try:
        # Windows PostgreSQL children can retain captured pipe handles after pg_ctl exits.
        with (temp / "control.log").open("wb") as control_log:
            subprocess.run(
                [
                    pg_ctl,
                    "-D",
                    str(data),
                    "-l",
                    str(temp / "postgres.log"),
                    "-o",
                    f"-h 127.0.0.1 -p {port} -F",
                    "-w",
                    "start",
                ],
                check=True,
                stdout=control_log,
                stderr=subprocess.STDOUT,
                timeout=90,
            )
        started = True
        yield f"postgresql+psycopg://ecis_test:{password}@127.0.0.1:{port}/postgres"
    finally:
        if started:
            subprocess.run(
                [pg_ctl, "-D", str(data), "-m", "fast", "-w", "stop"],
                check=True,
                capture_output=True,
            )
        shutil.rmtree(temp)


@pytest.fixture
def database_url(postgres_url):
    base = make_url(postgres_url)
    database = f"ecis_test_{uuid4().hex}"
    admin_dsn = base.set(drivername="postgresql").render_as_string(hide_password=False)
    with psycopg.connect(admin_dsn, autocommit=True) as connection:
        connection.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(database)))
    url = base.set(database=database).render_as_string(hide_password=False)
    try:
        command.upgrade(migration_config(url), "head")
        yield url
    finally:
        with psycopg.connect(admin_dsn, autocommit=True) as connection:
            connection.execute(
                sql.SQL("DROP DATABASE {} WITH (FORCE)").format(sql.Identifier(database))
            )


@pytest.fixture
def db(database_url):
    engine = create_engine(database_url, hide_parameters=True)
    with Session(engine) as session, session.begin():
        seed(session)
    yield engine
    engine.dispose()


@pytest.fixture
def client(db, database_url):
    settings = Settings(
        _env_file=None,
        environment="test",
        database_url=database_url,
        auth_jwt_secret=TEST_JWT_SECRET,
        cors_origins=["http://localhost:3000"],
    )
    with TestClient(create_app(settings), raise_server_exceptions=False) as client:
        yield client


@pytest.fixture
def auth(token):
    return {"Authorization": f"Bearer {token()}"}
