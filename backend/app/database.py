from contextlib import contextmanager, nullcontext
from datetime import UTC, datetime
from pathlib import Path
from threading import RLock

from sqlalchemy import URL, create_engine, event, text
from sqlalchemy.orm import DeclarativeBase, sessionmaker
from sqlalchemy.pool import StaticPool


class Base(DeclarativeBase):
    pass


def now():
    return datetime.now(UTC).replace(tzinfo=None)


def timestamp(value):
    return value.isoformat(timespec="microseconds") + "Z" if value else None


class Database:
    def __init__(self, path):
        options = {"connect_args": {"check_same_thread": False}}
        self.connection_lock = RLock() if path == ":memory:" else nullcontext()
        if path == ":memory:":
            options["poolclass"] = StaticPool
        else:
            path = Path(path).expanduser().resolve()
            path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            if not path.exists():
                path.touch(mode=0o600, exist_ok=True)
        self.engine = create_engine(URL.create("sqlite", database=str(path)), **options)

        @event.listens_for(self.engine, "connect")
        def configure(connection, _):
            cursor = connection.cursor()
            cursor.execute("PRAGMA busy_timeout=5000")
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.execute("PRAGMA journal_mode=WAL")
            cursor.close()

        self.sessions = sessionmaker(self.engine, expire_on_commit=False)
        Base.metadata.create_all(self.engine)

    @contextmanager
    def read(self):
        with self.connection_lock, self.sessions() as session:
            yield session

    @contextmanager
    def write(self):
        # Reserve the writer before reading revisions or computing an update.
        with self.connection_lock, self.sessions.begin() as session:
            session.execute(text("BEGIN IMMEDIATE"))
            yield session
