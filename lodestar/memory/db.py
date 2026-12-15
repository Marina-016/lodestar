"""SQLite schema + FTS5（全文检索）。对应 PRD §10 Knowledge State / §11 Memory。

V0 明确不做向量库：结构化 JSON + SQLite + FTS5 全文检索，接口化以便以后换 embeddings。
"""
from __future__ import annotations

import sqlite3
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS concepts(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  name TEXT UNIQUE NOT NULL,
  status TEXT NOT NULL DEFAULT 'unknown',      -- known | partial | unknown | needs_review
  confidence TEXT NOT NULL DEFAULT 'low',       -- low | medium | high
  notes TEXT NOT NULL DEFAULT '[]',             -- json list[str]
  related TEXT NOT NULL DEFAULT '[]',           -- json list[str] 概念名
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);

CREATE VIRTUAL TABLE IF NOT EXISTS concepts_fts USING fts5(
  name, content='concepts', content_rowid='id', tokenize='porter unicode61'
);

CREATE TRIGGER IF NOT EXISTS concepts_ai AFTER INSERT ON concepts BEGIN
  INSERT INTO concepts_fts(rowid, name) VALUES (new.id, new.name);
END;
CREATE TRIGGER IF NOT EXISTS concepts_ad AFTER DELETE ON concepts BEGIN
  INSERT INTO concepts_fts(concepts_fts, rowid, name) VALUES('delete', old.id, old.name);
END;
CREATE TRIGGER IF NOT EXISTS concepts_au AFTER UPDATE ON concepts BEGIN
  INSERT INTO concepts_fts(concepts_fts, rowid, name) VALUES('delete', old.id, old.name);
  INSERT INTO concepts_fts(rowid, name) VALUES (new.id, new.name);
END;

CREATE TABLE IF NOT EXISTS research_tasks(
  id TEXT PRIMARY KEY,
  goal TEXT NOT NULL,
  conversation_id TEXT,
  plan TEXT,                        -- json
  queries TEXT,                     -- json
  status TEXT NOT NULL DEFAULT 'running',   -- running | finished | error
  llm_mode TEXT NOT NULL DEFAULT 'live',
  metrics TEXT,                     -- json：基础指标（来源数/搜索次数等）
  brief_md TEXT,
  created_at TEXT NOT NULL,
  finished_at TEXT
);

CREATE TABLE IF NOT EXISTS sources(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  task_id TEXT NOT NULL,
  source_type TEXT NOT NULL,        -- paper | web
  title TEXT NOT NULL,
  url TEXT NOT NULL,
  authors TEXT DEFAULT '[]',        -- json list[str]
  date TEXT,
  snippet TEXT,
  query TEXT,
  dedup_key TEXT,                   -- 归一化标题 或 arXiv id（强 key）
  rank INTEGER,
  reason TEXT,
  read_depth TEXT NOT NULL DEFAULT 'none',  -- abstract | full | none
  created_at TEXT NOT NULL,
  FOREIGN KEY(task_id) REFERENCES research_tasks(id)
);
CREATE INDEX IF NOT EXISTS idx_sources_task ON sources(task_id);

CREATE TABLE IF NOT EXISTS conversations(
  id TEXT PRIMARY KEY,
  title TEXT NOT NULL DEFAULT '新对话',
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS messages(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  conversation_id TEXT NOT NULL,
  role TEXT NOT NULL,
  kind TEXT NOT NULL DEFAULT 'text',
  content TEXT NOT NULL DEFAULT '',
  task_id TEXT,
  metadata TEXT NOT NULL DEFAULT '{}',
  created_at TEXT NOT NULL,
  FOREIGN KEY(conversation_id) REFERENCES conversations(id),
  FOREIGN KEY(task_id) REFERENCES research_tasks(id)
);
CREATE INDEX IF NOT EXISTS idx_messages_conversation ON messages(conversation_id, id);

CREATE TABLE IF NOT EXISTS knowledge_updates(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  task_id TEXT NOT NULL,
  concept TEXT NOT NULL,
  action TEXT NOT NULL,             -- create | update
  proposal TEXT NOT NULL,           -- json {old, new, evidence, reasoning, claims}
  status TEXT NOT NULL DEFAULT 'pending',  -- pending | applied | rejected
  created_at TEXT NOT NULL,
  confirmed_at TEXT,
  FOREIGN KEY(task_id) REFERENCES research_tasks(id)
);

CREATE TABLE IF NOT EXISTS memory_reviews(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  concept TEXT NOT NULL,
  decision TEXT NOT NULL,
  old_status TEXT NOT NULL,
  new_status TEXT NOT NULL,
  reason TEXT NOT NULL DEFAULT '',
  reviewed_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_memory_reviews_concept ON memory_reviews(concept, reviewed_at DESC);

CREATE TABLE IF NOT EXISTS feedback(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  task_id TEXT NOT NULL,
  usefulness INTEGER,               -- 0..5（NULL=未填）
  best_item TEXT,
  repeated_item TEXT,
  note TEXT,
  created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS trace_events(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  task_id TEXT NOT NULL,
  seq INTEGER NOT NULL,
  ts TEXT NOT NULL,
  kind TEXT NOT NULL,
  data TEXT,                        -- json
  FOREIGN KEY(task_id) REFERENCES research_tasks(id)
);
CREATE INDEX IF NOT EXISTS idx_trace_task ON trace_events(task_id, seq);

CREATE TABLE IF NOT EXISTS eval_runs(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  case_id TEXT NOT NULL,
  task_id TEXT,
  llm_mode TEXT NOT NULL,
  scores TEXT,                      -- json
  verdict TEXT NOT NULL,            -- pass | fail | warn
  created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS experiments(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  task_id TEXT,
  hypothesis TEXT NOT NULL,
  description TEXT,
  source_claim TEXT,
  build_status TEXT NOT NULL DEFAULT 'draft',   -- draft | building | built | failed
  output_dir TEXT,
  metrics TEXT NOT NULL DEFAULT '{}',
  created_at TEXT NOT NULL,
  built_at TEXT,
  last_run_at TEXT,
  FOREIGN KEY(task_id) REFERENCES research_tasks(id)
);

CREATE TABLE IF NOT EXISTS projects(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  name TEXT NOT NULL UNIQUE,
  url TEXT,
  description TEXT,
  tech_stack TEXT DEFAULT '[]',       -- json list[str]
  status TEXT NOT NULL DEFAULT 'idea', -- active | paused | archived | idea
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS project_documents(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  project_id INTEGER NOT NULL,
  path TEXT NOT NULL,
  title TEXT NOT NULL,
  content TEXT NOT NULL,
  url TEXT,
  source TEXT NOT NULL DEFAULT 'local', -- local | github
  indexed_at TEXT NOT NULL,
  UNIQUE(project_id, path),
  FOREIGN KEY(project_id) REFERENCES projects(id)
);
CREATE INDEX IF NOT EXISTS idx_project_documents_project ON project_documents(project_id, path);
CREATE VIRTUAL TABLE IF NOT EXISTS project_documents_fts USING fts5(
  path, title, content, content='project_documents', content_rowid='id', tokenize='porter unicode61'
);
CREATE TRIGGER IF NOT EXISTS project_documents_ai AFTER INSERT ON project_documents BEGIN
  INSERT INTO project_documents_fts(rowid, path, title, content) VALUES (new.id, new.path, new.title, new.content);
END;
CREATE TRIGGER IF NOT EXISTS project_documents_ad AFTER DELETE ON project_documents BEGIN
  INSERT INTO project_documents_fts(project_documents_fts, rowid, path, title, content) VALUES('delete', old.id, old.path, old.title, old.content);
END;
CREATE TRIGGER IF NOT EXISTS project_documents_au AFTER UPDATE ON project_documents BEGIN
  INSERT INTO project_documents_fts(project_documents_fts, rowid, path, title, content) VALUES('delete', old.id, old.path, old.title, old.content);
  INSERT INTO project_documents_fts(rowid, path, title, content) VALUES (new.id, new.path, new.title, new.content);
END;
"""


def _migrate(conn: sqlite3.Connection) -> None:
    """幂等迁移：老库补充新列（V1-R1 为 sources 增加 venue 元数据字段）。"""
    cols = {r[1] for r in conn.execute("PRAGMA table_info(sources)").fetchall()}
    for col, ddl in (("venue", "TEXT"), ("is_published", "INTEGER"), ("external_ids", "TEXT")):
        if col not in cols:
            conn.execute(f"ALTER TABLE sources ADD COLUMN {col} {ddl}")
    task_cols = {r[1] for r in conn.execute("PRAGMA table_info(research_tasks)").fetchall()}
    if "conversation_id" not in task_cols:
        conn.execute("ALTER TABLE research_tasks ADD COLUMN conversation_id TEXT")
    experiment_cols = {r[1] for r in conn.execute("PRAGMA table_info(experiments)").fetchall()}
    for col, ddl in (("metrics", "TEXT NOT NULL DEFAULT '{}'"), ("last_run_at", "TEXT")):
        if col not in experiment_cols:
            conn.execute(f"ALTER TABLE experiments ADD COLUMN {col} {ddl}")
    # Early snapshots indexed only paths/titles. Rebuild once so body retrieval works too.
    try:
        fts_cols = {r[1] for r in conn.execute("PRAGMA table_info(project_documents_fts)").fetchall()}
        if fts_cols and "content" not in fts_cols:
            conn.executescript("""
            DROP TRIGGER IF EXISTS project_documents_ai;
            DROP TRIGGER IF EXISTS project_documents_ad;
            DROP TRIGGER IF EXISTS project_documents_au;
            DROP TABLE IF EXISTS project_documents_fts;
            CREATE VIRTUAL TABLE project_documents_fts USING fts5(
              path, title, content, content='project_documents', content_rowid='id', tokenize='porter unicode61'
            );
            CREATE TRIGGER project_documents_ai AFTER INSERT ON project_documents BEGIN
              INSERT INTO project_documents_fts(rowid,path,title,content) VALUES (new.id,new.path,new.title,new.content);
            END;
            CREATE TRIGGER project_documents_ad AFTER DELETE ON project_documents BEGIN
              INSERT INTO project_documents_fts(project_documents_fts,rowid,path,title,content) VALUES('delete',old.id,old.path,old.title,old.content);
            END;
            CREATE TRIGGER project_documents_au AFTER UPDATE ON project_documents BEGIN
              INSERT INTO project_documents_fts(project_documents_fts,rowid,path,title,content) VALUES('delete',old.id,old.path,old.title,old.content);
              INSERT INTO project_documents_fts(rowid,path,title,content) VALUES (new.id,new.path,new.title,new.content);
            END;
            INSERT INTO project_documents_fts(rowid,path,title,content) SELECT id,path,title,content FROM project_documents;
            """)
    except sqlite3.OperationalError:
        pass
    conn.commit()


def open_db(db_path: Path, *, initialize: bool = True) -> sqlite3.Connection:
    db_path = Path(db_path)
    if not initialize:
        conn = sqlite3.connect(db_path.absolute().as_uri() + '?mode=rw', uri=True)
        conn.row_factory = sqlite3.Row
        return conn
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.executescript(SCHEMA)
    from lodestar.memory.learning import SCHEMA as LEARNING_SCHEMA
    conn.executescript(LEARNING_SCHEMA)
    from lodestar.memory.sessions import SCHEMA as SESSION_SCHEMA
    conn.executescript(SESSION_SCHEMA)
    from lodestar.memory.watch import SCHEMA as WATCH_SCHEMA
    conn.executescript(WATCH_SCHEMA)
    from lodestar.memory.papers import SCHEMA as PAPER_LIBRARY_SCHEMA
    conn.executescript(PAPER_LIBRARY_SCHEMA)
    _migrate(conn)
    conn.commit()
    return conn
