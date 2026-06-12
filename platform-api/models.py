import sqlite3
import os
import uuid
from datetime import datetime

# Using SQLite for simplicity — easy to run locally
# In production swap with PostgreSQL (RDS)
DB_PATH = os.getenv("DB_PATH", "./platform.db")

def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    conn = get_db()
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS apps (
            id          TEXT PRIMARY KEY,
            name        TEXT UNIQUE NOT NULL,
            repo_url    TEXT UNIQUE NOT NULL,
            ecr_repo    TEXT NOT NULL,
            namespace   TEXT NOT NULL,
            runtime     TEXT DEFAULT 'python',
            created_at  TEXT DEFAULT CURRENT_TIMESTAMP
        );

        CREATE TABLE IF NOT EXISTS pipelines (
            id          TEXT PRIMARY KEY,
            app_id      TEXT NOT NULL,
            commit_sha  TEXT NOT NULL,
            commit_msg  TEXT,
            pusher      TEXT,
            status      TEXT DEFAULT 'queued',
            started_at  TEXT,
            finished_at TEXT,
            duration_s  INTEGER,
            created_at  TEXT DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (app_id) REFERENCES apps(id)
        );
    """)
    conn.commit()
    conn.close()
    print("✅ Database tables ready")

def get_app_by_repo(repo_full_name: str):
    conn = get_db()
    row = conn.execute(
        "SELECT * FROM apps WHERE repo_url LIKE ?",
        (f"%{repo_full_name}%",)
    ).fetchone()
    conn.close()
    return dict(row) if row else None

def get_all_apps():
    conn = get_db()
    rows = conn.execute("SELECT * FROM apps ORDER BY created_at DESC").fetchall()
    conn.close()
    return [dict(r) for r in rows]

def get_pipelines(app_id: str, limit: int = 10):
    conn = get_db()
    rows = conn.execute(
        "SELECT * FROM pipelines WHERE app_id=? ORDER BY created_at DESC LIMIT ?",
        (app_id, limit)
    ).fetchall()
    conn.close()
    return [dict(r) for r in rows]

def create_pipeline(app_id, commit_sha, commit_msg, pusher):
    pipeline_id = str(uuid.uuid4())[:8]
    conn = get_db()
    conn.execute(
        """INSERT INTO pipelines
           (id, app_id, commit_sha, commit_msg, pusher, status, created_at)
           VALUES (?, ?, ?, ?, ?, 'queued', ?)""",
        (pipeline_id, app_id, commit_sha, commit_msg, pusher,
         datetime.utcnow().isoformat())
    )
    conn.commit()
    conn.close()
    return pipeline_id

def update_pipeline_status(pipeline_id, status, duration_s=None):
    conn = get_db()
    conn.execute(
        """UPDATE pipelines
           SET status=?, finished_at=?, duration_s=?
           WHERE id=?""",
        (status, datetime.utcnow().isoformat(), duration_s, pipeline_id)
    )
    conn.commit()
    conn.close()

def register_app_in_db(name, repo_url, ecr_repo, namespace, runtime="python"):
    app_id = str(uuid.uuid4())[:8]
    conn = get_db()
    conn.execute(
        """INSERT INTO apps (id, name, repo_url, ecr_repo, namespace, runtime)
           VALUES (?, ?, ?, ?, ?, ?)""",
        (app_id, name, repo_url, ecr_repo, namespace, runtime)
    )
    conn.commit()
    conn.close()
    return app_id