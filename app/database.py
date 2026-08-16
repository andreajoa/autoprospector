import aiosqlite
import os
from datetime import datetime, timezone

DB_PATH = os.path.join(os.path.dirname(os.path.dirname(__file__)), "prospector.db")


async def get_db():
    db = await aiosqlite.connect(DB_PATH)
    db.row_factory = aiosqlite.Row
    await db.execute("PRAGMA journal_mode=WAL")
    await db.execute("PRAGMA foreign_keys=ON")
    return db


async def init_db():
    db = await get_db()
    try:
        await db.executescript("""
            CREATE TABLE IF NOT EXISTS leads (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                business_name TEXT NOT NULL,
                place_id TEXT UNIQUE,
                address TEXT DEFAULT '',
                city TEXT DEFAULT '',
                phone TEXT DEFAULT '',
                email TEXT DEFAULT '',
                website TEXT DEFAULT '',
                category TEXT DEFAULT '',
                rating REAL DEFAULT 0,
                review_count INTEGER DEFAULT 0,
                website_score INTEGER DEFAULT 0,
                site_issues TEXT DEFAULT '[]',
                status TEXT DEFAULT 'discovered',
                mockup_url TEXT DEFAULT '',
                stripe_payment_link TEXT DEFAULT '',
                stripe_session_id TEXT DEFAULT '',
                amount_brl INTEGER DEFAULT 0,
                paid_at TEXT,
                delivered_at TEXT,
                delivered_url TEXT DEFAULT '',
                delivered_credentials TEXT DEFAULT '',
                notes TEXT DEFAULT '',
                created_at TEXT DEFAULT (datetime('now')),
                updated_at TEXT DEFAULT (datetime('now'))
            );

            CREATE TABLE IF NOT EXISTS conversations (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                lead_id INTEGER NOT NULL REFERENCES leads(id),
                channel TEXT NOT NULL DEFAULT 'email',
                direction TEXT NOT NULL DEFAULT 'outbound',
                subject TEXT DEFAULT '',
                body TEXT NOT NULL,
                message_id TEXT DEFAULT '',
                in_reply_to TEXT DEFAULT '',
                status TEXT DEFAULT 'sent',
                created_at TEXT DEFAULT (datetime('now'))
            );

            CREATE TABLE IF NOT EXISTS pipeline_config (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                key TEXT UNIQUE NOT NULL,
                value TEXT NOT NULL DEFAULT '',
                updated_at TEXT DEFAULT (datetime('now'))
            );

            CREATE INDEX IF NOT EXISTS idx_leads_status ON leads(status);
            CREATE INDEX IF NOT EXISTS idx_leads_place_id ON leads(place_id);
            CREATE INDEX IF NOT EXISTS idx_conversations_lead ON conversations(lead_id);
            CREATE INDEX IF NOT EXISTS idx_conversations_message_id ON conversations(message_id);
        """)
        await db.commit()
    finally:
        await db.close()


# ── Lead status flow ────────────────────────────────────────────
# discovered → scored → contacted → replied → negotiating → closed → paid → delivered
LEAD_STATUSES = [
    "discovered",   # Found on Google Maps
    "scored",       # Website scored, contact extracted
    "contacted",    # First outreach email/WhatsApp sent
    "replied",      # Lead replied to outreach
    "negotiating",  # AI is negotiating
    "closed",       # Deal closed, payment link sent
    "paid",         # Payment received
    "building",     # Website being generated
    "delivered",    # Website delivered with credentials
    "lost",         # Lead declined or went cold
]


async def update_lead_status(lead_id: int, status: str, **extra):
    db = await get_db()
    try:
        sets = ["status = ?", "updated_at = datetime('now')"]
        params = [status]
        for k, v in extra.items():
            sets.append(f"{k} = ?")
            params.append(v)
        params.append(lead_id)
        await db.execute(
            f"UPDATE leads SET {', '.join(sets)} WHERE id = ?",
            params,
        )
        await db.commit()
    finally:
        await db.close()


async def add_conversation(lead_id: int, channel: str, direction: str, body: str, **extra):
    db = await get_db()
    try:
        cols = ["lead_id", "channel", "direction", "body"]
        vals = [lead_id, channel, direction, body]
        for k, v in extra.items():
            cols.append(k)
            vals.append(v)
        placeholders = ", ".join(["?"] * len(vals))
        await db.execute(
            f"INSERT INTO conversations ({', '.join(cols)}) VALUES ({placeholders})",
            vals,
        )
        await db.commit()
    finally:
        await db.close()
