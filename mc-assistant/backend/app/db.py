import sqlite3, time
from pathlib import Path

DB = Path(__file__).resolve().parents[2] / "data" / "mc.db"
DB.parent.mkdir(exist_ok=True)

def _c():
    c = sqlite3.connect(DB)
    c.row_factory = sqlite3.Row
    return c

def init():
    with _c() as c:
        c.executescript("""
        CREATE TABLE IF NOT EXISTS conversations(id INTEGER PRIMARY KEY, title TEXT, created REAL);
        CREATE TABLE IF NOT EXISTS messages(id INTEGER PRIMARY KEY, conv_id INTEGER, role TEXT,
            content TEXT, provider TEXT, model TEXT, created REAL);
        """)

def new_conv(title):
    with _c() as c:
        return c.execute("INSERT INTO conversations(title,created) VALUES(?,?)", (title, time.time())).lastrowid

def add(conv_id, role, content, provider=None, model=None):
    with _c() as c:
        c.execute("INSERT INTO messages(conv_id,role,content,provider,model,created) VALUES(?,?,?,?,?,?)",
                  (conv_id, role, content, provider, model, time.time()))

def history(conv_id):
    with _c() as c:
        rows = c.execute("SELECT role,content FROM messages WHERE conv_id=? ORDER BY id", (conv_id,)).fetchall()
    return [dict(r) for r in rows]

def conversations():
    with _c() as c:
        return [dict(r) for r in c.execute("SELECT id,title FROM conversations ORDER BY id DESC")]
