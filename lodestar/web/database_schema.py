"""Read the SQLite schema for the databases used by the engineering page."""
from contextlib import closing
from pathlib import Path
import sqlite3


def _rows(conn, sql, *values):
    return [dict(row) for row in conn.execute(sql, values)]


def _objects(conn):
    objects = _rows(conn, """
        SELECT name, type, sql FROM sqlite_schema
        WHERE type IN ('table', 'view') AND substr(name, 1, 7) != 'sqlite_'
        ORDER BY name COLLATE NOCASE
    """)
    for entry in objects:
        name = entry['name']
        entry['columns'] = _rows(conn, """
            SELECT name, type, "notnull" AS not_null, dflt_value AS default_sql, pk, hidden
            FROM pragma_table_xinfo(?) ORDER BY cid
        """, name)
        entry['foreign_keys'] = _rows(conn, """
            SELECT id, seq, "table" AS target, "from" AS source_column, "to" AS target_column,
                   on_update, on_delete
            FROM pragma_foreign_key_list(?) ORDER BY id, seq
        """, name)
        entry['indexes'] = _rows(conn, """
            SELECT i.name, i."unique" AS is_unique, i.origin, i.partial, s.sql
            FROM pragma_index_list(?) AS i LEFT JOIN sqlite_schema AS s
                ON s.type = 'index' AND s.name = i.name
            ORDER BY i.name COLLATE NOCASE
        """, name)
        for index in entry['indexes']:
            index['columns'] = _rows(conn, """
                SELECT name, cid, "desc" AS descending, coll AS collation
                FROM pragma_index_xinfo(?) WHERE "key" = 1 ORDER BY seqno
            """, index['name'])
    return objects


def _database(path):
    path = Path(path)
    if not path.is_file():
        return {'status': 'missing', 'objects': []}
    try:
        with closing(sqlite3.connect(path.resolve().as_uri() + '?mode=ro', uri=True, timeout=3)) as conn:
            conn.row_factory = sqlite3.Row
            conn.execute('BEGIN')
            return {'status': 'ready', 'objects': _objects(conn)}
    except sqlite3.Error:
        return {'status': 'unavailable', 'objects': []}


def snapshot(application, revisions):
    return {'databases': [
        {'id': 'application', 'label': '应用数据库', 'file': 'web.db', **_database(application)},
        {'id': 'revisions', 'label': '工程文档修订库', 'file': 'engineering/revisions.db',
         **_database(revisions)},
    ]}
