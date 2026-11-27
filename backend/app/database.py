from sqlalchemy import create_engine, text
from sqlalchemy.orm import declarative_base, sessionmaker
from app.config import settings

# SQLite needs connect_args={"check_same_thread": False} for multi-threaded FastAPI access
engine = create_engine(
    settings.DATABASE_URL,
    connect_args={"check_same_thread": False} if "sqlite" in settings.DATABASE_URL else {},
)

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

Base = declarative_base()


def ensure_sqlite_columns() -> None:
    """
    Non-destructive schema upgrade for existing local SQLite databases so
    newly added audit/release columns are always present without losing rows.
    """
    if "sqlite" not in settings.DATABASE_URL:
        return

    expected_columns = {
        "approval_requests": {
            "previous_present": "BOOLEAN",
            "previous_enabled": "BOOLEAN",
            "previous_value": "TEXT",
            "risk_level": "VARCHAR(16)",
            "risk_summary": "TEXT",
            "verified_enabled": "BOOLEAN",
            "verified_value": "TEXT",
            "executed_at": "DATETIME",
            "execution_error": "TEXT",
            "rolled_back_by": "VARCHAR(64)",
            "rolled_back_at": "DATETIME",
            "rollback_notes": "TEXT",
        },
        "audit_logs": {
            "environment": "VARCHAR(32)",
            "flag_name": "VARCHAR(128)",
            "approval_result": "VARCHAR(32)",
            "previous_state": "TEXT",
            "new_state": "TEXT",
        },
    }

    with engine.begin() as conn:
        for table_name, cols in expected_columns.items():
            existing = {
                row[1]
                for row in conn.execute(text(f"PRAGMA table_info({table_name})")).fetchall()
            }
            if not existing:
                continue
            for col_name, col_type in cols.items():
                if col_name not in existing:
                    conn.execute(
                        text(f"ALTER TABLE {table_name} ADD COLUMN {col_name} {col_type}")
                    )


def get_db():
    """Dependency that yields a database session for each request and closes it after."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
