from sqlalchemy import create_engine, inspect, text
from sqlalchemy.orm import declarative_base, sessionmaker
import os
from dotenv import load_dotenv

load_dotenv()

DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./nurse_etr.db")

engine = create_engine(
    DATABASE_URL,
    connect_args={"check_same_thread": False} if "sqlite" in DATABASE_URL else {}
)

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

Base = declarative_base()

# Dependency for FastAPI
def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def add_missing_columns():
    """Add columns that are newer than an existing database. create_all only creates whole tables."""
    columns = {c["name"] for c in inspect(engine).get_columns("appointments")}
    if "reminder_sent_at" not in columns:
        with engine.begin() as connection:
            connection.execute(text("ALTER TABLE appointments ADD COLUMN reminder_sent_at TIMESTAMP"))
