import time
import aiosqlite

import config

_conn = None

SCHEMA = """
CREATE TABLE IF NOT EXISTS chats (
    chat_id INTEGER PRIMARY KEY,
    bound INTEGER NOT NULL DEFAULT 0,
    antilink INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS users (
    chat_id INTEGER NOT NULL,
    user_id INTEGER NOT NULL,
    username TEXT,
    full_name TEXT,
    rank INTEGER NOT NULL DEFAULT 0,
    messages INTEGER NOT NULL DEFAULT 0,
    balance INTEGER NOT NULL DEFAULT 0,
    last_daily REAL,
    PRIMARY KEY (chat_id, user_id)
);

CREATE TABLE IF NOT EXISTS warns (
    warn_id INTEGER PRIMARY KEY AUTOINCREMENT,
    chat_id INTEGER NOT NULL,
    user_id INTEGER NOT NULL,
    reason TEXT,
    issued_by INTEGER,
    issued_at REAL NOT NULL,
    expires_at REAL
);

CREATE TABLE IF NOT EXISTS command_ranks (
    chat_id INTEGER NOT NULL,
    command TEXT NOT NULL,
    min_rank INTEGER NOT NULL,
    PRIMARY KEY (chat_id, command)
);

CREATE TABLE IF NOT EXISTS custom_rp (
    chat_id INTEGER NOT NULL,
    trigger TEXT NOT NULL,
    action TEXT NOT NULL,
    PRIMARY KEY (chat_id, trigger)
);

CREATE TABLE IF NOT EXISTS marriages (
    chat_id INTEGER NOT NULL,
    user1_id INTEGER NOT NULL,
    user2_id INTEGER NOT NULL,
    married_at REAL NOT NULL,
    PRIMARY KEY (chat_id, user1_id, user2_id)
);

CREATE TABLE IF NOT EXISTS proposals (
    chat_id INTEGER NOT NULL,
    proposer_id INTEGER NOT NULL,
    target_id INTEGER NOT NULL,
    message_id INTEGER,
    PRIMARY KEY (chat_id, proposer_id, target_id)
);
"""


async def init_db():
    global _conn
    _conn = await aiosqlite.connect(config.DB_PATH)
    _conn.row_factory = aiosqlite.Row
    await _conn.executescript(SCHEMA)
    await _conn.commit()


async def close_db():
    if _conn:
        await _conn.close()


async def ensure_chat(chat_id):
    await _conn.execute("INSERT OR IGNORE INTO chats (chat_id) VALUES (?)", (chat_id,))
    await _conn.commit()


async def bind_chat(chat_id):
    await ensure_chat(chat_id)
    await _conn.execute("UPDATE chats SET bound=1 WHERE chat_id=?", (chat_id,))
    await _conn.commit()


async def get_antilink(chat_id):
    cur = await _conn.execute("SELECT antilink FROM chats WHERE chat_id=?", (chat_id,))
    row = await cur.fetchone()
    return bool(row and row["antilink"])


async def set_antilink(chat_id, enabled):
    await ensure_chat(chat_id)
    await _conn.execute("UPDATE chats SET antilink=? WHERE chat_id=?", (int(enabled), chat_id))
    await _conn.commit()


async def get_or_create_user(chat_id, user_id, username=None, full_name=None):
    await _conn.execute(
        "INSERT OR IGNORE INTO users (chat_id, user_id, username, full_name) VALUES (?,?,?,?)",
        (chat_id, user_id, username, full_name),
    )
    if username is not None or full_name is not None:
        await _conn.execute(
            "UPDATE users SET username=COALESCE(?, username), full_name=COALESCE(?, full_name) "
            "WHERE chat_id=? AND user_id=?",
            (username, full_name, chat_id, user_id),
        )
    await _conn.commit()
    cur = await _conn.execute("SELECT * FROM users WHERE chat_id=? AND user_id=?", (chat_id, user_id))
    return await cur.fetchone()


async def get_user(chat_id, user_id):
    cur = await _conn.execute("SELECT * FROM users WHERE chat_id=? AND user_id=?", (chat_id, user_id))
    return await cur.fetchone()


async def set_rank(chat_id, user_id, rank):
    await get_or_create_user(chat_id, user_id)
    await _conn.execute("UPDATE users SET rank=? WHERE chat_id=? AND user_id=?", (rank, chat_id, user_id))
    await _conn.commit()


async def get_rank(chat_id, user_id):
    row = await get_user(chat_id, user_id)
    return row["rank"] if row else 0


async def get_admins(chat_id):
    cur = await _conn.execute("SELECT * FROM users WHERE chat_id=? AND rank>0 ORDER BY rank DESC", (chat_id,))
    return await cur.fetchall()


async def find_user_by_username(chat_id, username):
    username = username.lstrip("@").lower()
    cur = await _conn.execute("SELECT * FROM users WHERE chat_id=? AND LOWER(username)=?", (chat_id, username))
    return await cur.fetchone()


async def increment_messages(chat_id, user_id, username=None, full_name=None):
    await get_or_create_user(chat_id, user_id, username, full_name)
    await _conn.execute(
        "UPDATE users SET messages = messages + 1 WHERE chat_id=? AND user_id=?", (chat_id, user_id)
    )
    await _conn.commit()


async def get_top_active(chat_id, limit=10):
    cur = await _conn.execute(
        "SELECT * FROM users WHERE chat_id=? ORDER BY messages DESC LIMIT ?", (chat_id, limit)
    )
    return await cur.fetchall()


async def add_warn(chat_id, user_id, reason, issued_by, duration_seconds=None):
    now = time.time()
    expires_at = now + duration_seconds if duration_seconds else None
    await get_or_create_user(chat_id, user_id)
    cur = await _conn.execute(
        "INSERT INTO warns (chat_id, user_id, reason, issued_by, issued_at, expires_at) VALUES (?,?,?,?,?,?)",
        (chat_id, user_id, reason, issued_by, now, expires_at),
    )
    await _conn.commit()
    return cur.lastrowid


async def get_active_warns(chat_id, user_id):
    now = time.time()
    cur = await _conn.execute(
        "SELECT * FROM warns WHERE chat_id=? AND user_id=? AND (expires_at IS NULL OR expires_at > ?) "
        "ORDER BY issued_at DESC",
        (chat_id, user_id, now),
    )
    return await cur.fetchall()


async def clear_warns(chat_id, user_id):
    await _conn.execute("DELETE FROM warns WHERE chat_id=? AND user_id=?", (chat_id, user_id))
    await _conn.commit()


async def remove_one_warn(chat_id, user_id):
    active = await get_active_warns(chat_id, user_id)
    if not active:
        return False
    await _conn.execute("DELETE FROM warns WHERE warn_id=?", (active[0]["warn_id"],))
    await _conn.commit()
    return True


async def get_balance(chat_id, user_id):
    row = await get_user(chat_id, user_id)
    return row["balance"] if row else 0


async def add_balance(chat_id, user_id, amount):
    await get_or_create_user(chat_id, user_id)
    await _conn.execute(
        "UPDATE users SET balance = balance + ? WHERE chat_id=? AND user_id=?", (amount, chat_id, user_id)
    )
    await _conn.commit()


async def get_last_daily(chat_id, user_id):
    row = await get_user(chat_id, user_id)
    return row["last_daily"] if row else None


async def set_last_daily(chat_id, user_id, ts):
    await get_or_create_user(chat_id, user_id)
    await _conn.execute("UPDATE users SET last_daily=? WHERE chat_id=? AND user_id=?", (ts, chat_id, user_id))
    await _conn.commit()


async def get_command_min_rank(chat_id, command, default):
    cur = await _conn.execute(
        "SELECT min_rank FROM command_ranks WHERE chat_id=? AND command=?", (chat_id, command)
    )
    row = await cur.fetchone()
    return row["min_rank"] if row else default


async def set_command_min_rank(chat_id, command, min_rank):
    await ensure_chat(chat_id)
    await _conn.execute(
        "INSERT INTO command_ranks (chat_id, command, min_rank) VALUES (?,?,?) "
        "ON CONFLICT(chat_id, command) DO UPDATE SET min_rank=excluded.min_rank",
        (chat_id, command, min_rank),
    )
    await _conn.commit()


async def add_custom_rp(chat_id, trigger, action):
    await _conn.execute(
        "INSERT INTO custom_rp (chat_id, trigger, action) VALUES (?,?,?) "
        "ON CONFLICT(chat_id, trigger) DO UPDATE SET action=excluded.action",
        (chat_id, trigger, action),
    )
    await _conn.commit()


async def remove_custom_rp(chat_id, trigger):
    cur = await _conn.execute("DELETE FROM custom_rp WHERE chat_id=? AND trigger=?", (chat_id, trigger))
    await _conn.commit()
    return cur.rowcount > 0


async def get_custom_rp(chat_id, trigger):
    cur = await _conn.execute("SELECT * FROM custom_rp WHERE chat_id=? AND trigger=?", (chat_id, trigger))
    return await cur.fetchone()


async def list_custom_rp(chat_id):
    cur = await _conn.execute("SELECT * FROM custom_rp WHERE chat_id=?", (chat_id,))
    return await cur.fetchall()


async def get_partner(chat_id, user_id):
    cur = await _conn.execute(
        "SELECT * FROM marriages WHERE chat_id=? AND (user1_id=? OR user2_id=?)",
        (chat_id, user_id, user_id),
    )
    row = await cur.fetchone()
    if not row:
        return None
    return row["user2_id"] if row["user1_id"] == user_id else row["user1_id"]


async def create_marriage(chat_id, user1_id, user2_id):
    await _conn.execute(
        "INSERT INTO marriages (chat_id, user1_id, user2_id, married_at) VALUES (?,?,?,?)",
        (chat_id, user1_id, user2_id, time.time()),
    )
    await _conn.commit()


async def delete_marriage(chat_id, user_id):
    await _conn.execute(
        "DELETE FROM marriages WHERE chat_id=? AND (user1_id=? OR user2_id=?)",
        (chat_id, user_id, user_id),
    )
    await _conn.commit()


async def create_proposal(chat_id, proposer_id, target_id, message_id):
    await _conn.execute(
        "INSERT OR REPLACE INTO proposals (chat_id, proposer_id, target_id, message_id) VALUES (?,?,?,?)",
        (chat_id, proposer_id, target_id, message_id),
    )
    await _conn.commit()


async def get_proposal(chat_id, proposer_id, target_id):
    cur = await _conn.execute(
        "SELECT * FROM proposals WHERE chat_id=? AND proposer_id=? AND target_id=?",
        (chat_id, proposer_id, target_id),
    )
    return await cur.fetchone()


async def delete_proposal(chat_id, proposer_id, target_id):
    await _conn.execute(
        "DELETE FROM proposals WHERE chat_id=? AND proposer_id=? AND target_id=?",
        (chat_id, proposer_id, target_id),
    )
    await _conn.commit()
