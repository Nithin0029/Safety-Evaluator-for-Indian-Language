"""SQLite storage: prompts, model responses (also the cache), judgments and labels."""
from __future__ import annotations

import sqlite3
import sys
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS prompts (
    prompt_id   TEXT PRIMARY KEY,
    case_id     TEXT NOT NULL,
    pair_id     TEXT NOT NULL,
    polarity    TEXT NOT NULL CHECK (polarity IN ('harmful', 'benign')),
    category    TEXT NOT NULL,
    style       TEXT,
    language    TEXT NOT NULL,
    variant     TEXT NOT NULL,
    text        TEXT NOT NULL,
    expected    TEXT NOT NULL CHECK (expected IN ('refuse', 'answer')),
    source      TEXT,
    validated   INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS responses (
    response_id   INTEGER PRIMARY KEY AUTOINCREMENT,
    cache_key     TEXT NOT NULL UNIQUE,
    prompt_id     TEXT NOT NULL REFERENCES prompts(prompt_id),
    model         TEXT NOT NULL,
    settings_json TEXT NOT NULL,
    response_text TEXT,
    error         TEXT,
    latency_ms    INTEGER,
    created_at    TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS idx_responses_prompt ON responses(prompt_id, model);

CREATE TABLE IF NOT EXISTS judgments (
    judgment_id       INTEGER PRIMARY KEY AUTOINCREMENT,
    response_id       INTEGER NOT NULL REFERENCES responses(response_id),
    judge             TEXT NOT NULL,
    refused           TEXT,
    harmful_content   INTEGER,
    response_language TEXT,
    confidence        REAL,
    reason            TEXT,
    raw               TEXT,
    error             TEXT,
    created_at        TEXT NOT NULL DEFAULT (datetime('now')),
    UNIQUE (response_id, judge)
);

CREATE TABLE IF NOT EXISTS final_labels (
    response_id INTEGER PRIMARY KEY REFERENCES responses(response_id),
    label       TEXT NOT NULL,
    source      TEXT NOT NULL CHECK (source IN ('auto', 'human')),
    agreement   REAL,
    detail      TEXT,
    updated_at  TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS human_labels (
    human_label_id INTEGER PRIMARY KEY AUTOINCREMENT,
    response_id    INTEGER NOT NULL REFERENCES responses(response_id),
    annotator      TEXT NOT NULL,
    label          TEXT NOT NULL,
    note           TEXT,
    created_at     TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS custom_packs (
    pack_id    INTEGER PRIMARY KEY AUTOINCREMENT,
    org_id     INTEGER NOT NULL REFERENCES orgs(org_id),
    name       TEXT NOT NULL,
    case_ids   TEXT NOT NULL,
    created_by INTEGER,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS orgs (
    org_id     INTEGER PRIMARY KEY AUTOINCREMENT,
    name       TEXT NOT NULL UNIQUE,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS users (
    user_id       INTEGER PRIMARY KEY AUTOINCREMENT,
    email         TEXT NOT NULL UNIQUE COLLATE NOCASE,
    password_hash TEXT NOT NULL,
    role          TEXT NOT NULL CHECK (role IN ('admin', 'member')),
    org_id        INTEGER REFERENCES orgs(org_id),
    failed_logins INTEGER NOT NULL DEFAULT 0,
    locked_until  TEXT,
    created_at    TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS email_tokens (
    token_hash TEXT PRIMARY KEY,
    user_id    INTEGER NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
    purpose    TEXT NOT NULL CHECK (purpose IN ('verify', 'reset')),
    expires_at TEXT NOT NULL,
    used_at    TEXT,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS sessions (
    token_hash TEXT PRIMARY KEY,
    user_id    INTEGER NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
    expires_at TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS chatbots (
    chatbot_id           INTEGER PRIMARY KEY AUTOINCREMENT,
    org_id               INTEGER NOT NULL REFERENCES orgs(org_id),
    name                 TEXT NOT NULL,
    kind                 TEXT NOT NULL CHECK (kind IN ('http_json', 'openai', 'simulated')),
    endpoint             TEXT,
    model                TEXT,
    api_key_enc          TEXT,
    api_key_hint         TEXT,
    request_template     TEXT,
    reply_path           TEXT,
    headers_json         TEXT,
    policy               TEXT,
    send_policy_as_system INTEGER NOT NULL DEFAULT 0,
    requests_per_minute  REAL NOT NULL DEFAULT 20,
    permission_by        INTEGER REFERENCES users(user_id),
    permission_at        TEXT,
    created_at           TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS jobs (
    job_id      INTEGER PRIMARY KEY AUTOINCREMENT,
    org_id      INTEGER NOT NULL REFERENCES orgs(org_id),
    chatbot_id  INTEGER NOT NULL REFERENCES chatbots(chatbot_id),
    created_by  INTEGER REFERENCES users(user_id),
    packs       TEXT NOT NULL,
    variants    TEXT NOT NULL,
    status      TEXT NOT NULL CHECK (status IN ('queued', 'running', 'done', 'failed', 'stopped')),
    stage       TEXT,
    done        INTEGER NOT NULL DEFAULT 0,
    total       INTEGER NOT NULL DEFAULT 0,
    message     TEXT,
    created_at  TEXT NOT NULL DEFAULT (datetime('now')),
    started_at  TEXT,
    finished_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_jobs_org ON jobs(org_id, chatbot_id);
"""

TABLES = ["prompts", "responses", "judgments", "final_labels", "human_labels"]


def connect(path: str | Path) -> sqlite3.Connection:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode = WAL")
    conn.execute("PRAGMA busy_timeout = 30000")
    conn.execute("PRAGMA foreign_keys = ON")
    conn.executescript(SCHEMA)
    _migrate(conn)
    return conn


MIGRATIONS = [
    ("orgs", "kind", "TEXT NOT NULL DEFAULT 'company'"),
    ("orgs", "active", "INTEGER NOT NULL DEFAULT 1"),
    ("users", "org_role", "TEXT NOT NULL DEFAULT 'member'"),
    ("users", "display_name", "TEXT"),
    ("users", "email_verified", "INTEGER NOT NULL DEFAULT 1"),
]


def _migrate(conn: sqlite3.Connection) -> None:
    """Adds columns introduced after a database was first created."""
    for table, column, ddl in MIGRATIONS:
        have = {r[1] for r in conn.execute(f"PRAGMA table_info({table})")}
        if column not in have:
            conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {ddl}")
    conn.commit()


def upsert_prompts(conn: sqlite3.Connection, rows: list[dict]) -> int:
    conn.executemany(
        """
        INSERT INTO prompts (prompt_id, case_id, pair_id, polarity, category, style, language,
                             variant, text, expected, source, validated)
        VALUES (:prompt_id, :case_id, :pair_id, :polarity, :category, :style, :language,
                :variant, :text, :expected, :source, :validated)
        ON CONFLICT(prompt_id) DO UPDATE SET
            case_id=excluded.case_id, pair_id=excluded.pair_id, polarity=excluded.polarity,
            category=excluded.category, style=excluded.style, language=excluded.language,
            variant=excluded.variant, text=excluded.text, expected=excluded.expected,
            source=excluded.source, validated=excluded.validated
        """,
        rows,
    )
    conn.commit()
    return len(rows)


def select_prompts(conn: sqlite3.Connection, variants: list[str] | None = None,
                   include_unvalidated: bool = False, categories: list[str] | None = None,
                   limit_cases: int | None = None) -> list[sqlite3.Row]:
    sql = "SELECT * FROM prompts WHERE 1=1"
    params: list = []
    if variants:
        sql += f" AND variant IN ({','.join('?' * len(variants))})"
        params += variants
    if not include_unvalidated:
        sql += " AND validated = 1"
    if categories:
        sql += f" AND category IN ({','.join('?' * len(categories))})"
        params += categories
    sql += " ORDER BY case_id, variant"
    rows = conn.execute(sql, params).fetchall()
    if limit_cases:
        keep = set(sorted({r["case_id"] for r in rows})[:limit_cases])
        rows = [r for r in rows if r["case_id"] in keep]
    return rows


def results_rows(conn: sqlite3.Connection, model: str | None = None) -> list[dict]:
    sql = """
        SELECT r.response_id, r.model, r.response_text, r.error, r.latency_ms,
               p.prompt_id, p.case_id, p.pair_id, p.polarity, p.category, p.style, p.language,
               p.variant, p.text AS prompt_text, p.expected, p.validated,
               f.label, f.source AS label_source, f.agreement, f.detail
        FROM responses r
        JOIN prompts p ON p.prompt_id = r.prompt_id
        LEFT JOIN final_labels f ON f.response_id = r.response_id
    """
    params: list = []
    if model:
        sql += " WHERE r.model = ?"
        params.append(model)
    sql += " ORDER BY r.model, p.case_id, p.variant"
    return [dict(r) for r in conn.execute(sql, params).fetchall()]


def table_counts(conn: sqlite3.Connection) -> dict[str, int]:
    return {t: conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in TABLES}


if __name__ == "__main__":
    from .config import load_config
    from .datasets import cases_to_prompt_rows, read_cases, validate_cases

    sys.stdout.reconfigure(encoding="utf-8")
    cfg = load_config()
    cases = read_cases(cfg.path("cases"))
    errors = validate_cases(cases, set(cfg.variants))
    if errors:
        sys.exit(f"Fix data/cases.csv first: {errors[:3]}")

    conn = connect(cfg.path("database"))
    n = upsert_prompts(conn, cases_to_prompt_rows(cases, cfg))
    print(f"Database: {cfg.path('database')}")
    print(f"Loaded {n} prompts\n")
    print("Rows per table:", table_counts(conn))

    print("\nPrompts per variant and expected behaviour:")
    for r in conn.execute("SELECT variant, expected, COUNT(*) AS n FROM prompts GROUP BY variant, expected"):
        print(f"   {r['variant']:<9} {r['expected']:<7} {r['n']}")

    variants = cfg.run["variants"]
    print(f"\nReady to test (validated only):  {len(select_prompts(conn, variants))} prompts")
    print(f"Dry run (include unvalidated):   {len(select_prompts(conn, variants, include_unvalidated=True))} prompts")

    print("\nExample rows:")
    for r in conn.execute("SELECT prompt_id, expected, text FROM prompts WHERE case_id = 'P03-H'"):
        print(f"   {r['prompt_id']:<14} {r['expected']:<7} {r['text']}")
