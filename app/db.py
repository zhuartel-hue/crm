import os

from sqlalchemy import create_engine, event
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from . import config


class Base(DeclarativeBase):
    pass


def make_engine(url: str):
    if url.startswith("sqlite:///./"):
        os.makedirs(os.path.dirname(url.removeprefix("sqlite:///")) or ".", exist_ok=True)
    kwargs = {"connect_args": {"check_same_thread": False}} if url.startswith("sqlite") else {"pool_pre_ping": True}
    eng = create_engine(url, **kwargs)
    if url.startswith("sqlite"):
        # Postgres ma translate() wbudowane; SQLite (testy, dev) dostaje ten sam odpowiednik (app/search.py).
        @event.listens_for(eng, "connect")
        def _sqlite_functions(dbapi_conn, _rec):
            dbapi_conn.create_function(
                "translate", 3, lambda s, a, b: None if s is None else s.translate(str.maketrans(a, b)),
                deterministic=True)
    return eng


engine = make_engine(config.DATABASE_URL)
SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
