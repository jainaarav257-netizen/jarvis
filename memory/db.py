import sqlite3
import os

DB_PATH = os.path.join(os.path.dirname(__file__), "jarvis.db")


def get_conn():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    conn = get_conn()
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS memories (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            content TEXT NOT NULL,
            category TEXT DEFAULT 'general',
            created_at TEXT DEFAULT (datetime('now'))
        );
        CREATE VIRTUAL TABLE IF NOT EXISTS memories_fts
            USING fts5(content, content='memories', content_rowid='id');
        CREATE TRIGGER IF NOT EXISTS memories_ai AFTER INSERT ON memories BEGIN
            INSERT INTO memories_fts(rowid, content) VALUES (new.id, new.content);
        END;
        CREATE TRIGGER IF NOT EXISTS memories_ad AFTER DELETE ON memories BEGIN
            INSERT INTO memories_fts(memories_fts, rowid, content) VALUES ('delete', old.id, old.content);
        END;

        CREATE TABLE IF NOT EXISTS tasks (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL,
            status TEXT DEFAULT 'pending',
            created_at TEXT DEFAULT (datetime('now')),
            completed_at TEXT
        );

        CREATE TABLE IF NOT EXISTS notes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL,
            content TEXT NOT NULL,
            created_at TEXT DEFAULT (datetime('now'))
        );

        CREATE TABLE IF NOT EXISTS conversations (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            role TEXT NOT NULL,
            content TEXT NOT NULL,
            created_at TEXT DEFAULT (datetime('now'))
        );
    """)
    # Rebuild FTS index to stay in sync with memories table
    conn.execute("INSERT INTO memories_fts(memories_fts) VALUES('rebuild')")
    conn.commit()
    conn.close()


def remember(content: str, category: str = "general") -> str:
    conn = get_conn()
    conn.execute("INSERT INTO memories (content, category) VALUES (?, ?)", (content, category))
    conn.commit()
    conn.close()
    return f"Remembered: {content}"


def recall(query: str, limit: int = 6) -> list[str]:
    """Search memories. Tries FTS5 first, falls back to per-word LIKE search."""
    if not query or not query.strip():
        conn = get_conn()
        rows = conn.execute(
            "SELECT content FROM memories ORDER BY created_at DESC LIMIT ?", (limit,)
        ).fetchall()
        conn.close()
        return [r["content"] for r in rows]

    conn = get_conn()

    # 1. Try FTS5
    try:
        # Wrap each word in quotes for exact token matching
        words = [w for w in query.strip().split() if len(w) > 1]
        fts_query = " OR ".join(f'"{w}"' for w in words) if words else query
        rows = conn.execute(
            """SELECT m.content FROM memories_fts f
               JOIN memories m ON f.rowid = m.id
               WHERE memories_fts MATCH ?
               ORDER BY rank LIMIT ?""",
            (fts_query, limit)
        ).fetchall()
        if rows:
            conn.close()
            return [r["content"] for r in rows]
    except Exception:
        pass

    # 2. Fallback: per-word LIKE search, scored by how many words match
    words = [w for w in query.strip().split() if len(w) > 2]
    if not words:
        rows = conn.execute(
            "SELECT content FROM memories ORDER BY created_at DESC LIMIT ?", (limit,)
        ).fetchall()
        conn.close()
        return [r["content"] for r in rows]

    # Build a score expression: sum of (content LIKE '%word%') for each word
    score_parts = " + ".join(
        f"(CASE WHEN LOWER(content) LIKE ? THEN 1 ELSE 0 END)" for _ in words
    )
    params = [f"%{w.lower()}%" for w in words]
    sql = f"""
        SELECT content, ({score_parts}) AS score
        FROM memories
        WHERE score > 0
        ORDER BY score DESC, created_at DESC
        LIMIT ?
    """
    rows = conn.execute(sql, params + [limit]).fetchall()
    conn.close()
    return [r["content"] for r in rows]


def get_all_memories(limit: int = 20) -> list[dict]:
    conn = get_conn()
    rows = conn.execute(
        "SELECT * FROM memories ORDER BY created_at DESC LIMIT ?", (limit,)
    ).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def add_task(title: str) -> str:
    conn = get_conn()
    conn.execute("INSERT INTO tasks (title) VALUES (?)", (title,))
    conn.commit()
    conn.close()
    return f"Task added: {title}"


def complete_task(task_id: int) -> str:
    conn = get_conn()
    conn.execute(
        "UPDATE tasks SET status='completed', completed_at=datetime('now') WHERE id=?",
        (task_id,)
    )
    conn.commit()
    conn.close()
    return f"Task {task_id} completed."


def get_tasks(status: str = "pending") -> list[dict]:
    conn = get_conn()
    rows = conn.execute(
        "SELECT * FROM tasks WHERE status=? ORDER BY created_at DESC LIMIT 20", (status,)
    ).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def create_note(title: str, content: str) -> str:
    conn = get_conn()
    conn.execute("INSERT INTO notes (title, content) VALUES (?, ?)", (title, content))
    conn.commit()
    conn.close()
    return f"Note created: {title}"


def get_notes(limit: int = 10) -> list[dict]:
    conn = get_conn()
    rows = conn.execute(
        "SELECT * FROM notes ORDER BY created_at DESC LIMIT ?", (limit,)
    ).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def log_conversation(role: str, content: str):
    conn = get_conn()
    conn.execute(
        "INSERT INTO conversations (role, content) VALUES (?, ?)", (role, content)
    )
    conn.commit()
    conn.close()


def get_recent_conversation(limit: int = 20) -> list[dict]:
    conn = get_conn()
    rows = conn.execute(
        "SELECT role, content FROM conversations ORDER BY created_at DESC LIMIT ?",
        (limit,)
    ).fetchall()
    conn.close()
    return list(reversed([dict(r) for r in rows]))
