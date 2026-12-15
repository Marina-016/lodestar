"""Inspect real SQLite metadata without exporting application records."""
from contextlib import closing
from pathlib import Path
import json
import sqlite3
import tempfile
import unittest

from lodestar.web.database_schema import snapshot


class DatabaseSchemaTest(unittest.TestCase):
    def test_catalog_reads_live_metadata_only(self):
        with tempfile.TemporaryDirectory() as temp:
            main = Path(temp) / 'schema #1.db'
            revisions = Path(temp) / 'engineering' / 'revisions.db'
            with closing(sqlite3.connect(main)) as db:
                db.executescript("""
                    CREATE TABLE parent (a INTEGER, b TEXT, PRIMARY KEY(a, b));
                    CREATE TABLE "child data" (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        a INTEGER, value TEXT NOT NULL DEFAULT 'sample',
                        size INTEGER GENERATED ALWAYS AS (length(value)),
                        FOREIGN KEY(a, value) REFERENCES parent(a, b) ON DELETE CASCADE
                    );
                    CREATE UNIQUE INDEX child_size ON "child data"(length(value) DESC, a)
                        WHERE a IS NOT NULL;
                    CREATE VIEW "paper view" AS SELECT value FROM "child data";
                    INSERT INTO "child data" (value) VALUES ('private application record');
                """)
            data = snapshot(main, revisions)
            application, history = data['databases']
            self.assertEqual(application['status'], 'ready')
            entries = {item['name']: item for item in application['objects']}
            self.assertEqual(set(entries), {'parent', 'child data', 'paper view'})
            self.assertEqual(entries['paper view']['type'], 'view')
            self.assertEqual([column['pk'] for column in entries['parent']['columns']], [1, 2])
            child = entries['child data']
            self.assertEqual(child['columns'][2]['default_sql'], "'sample'")
            self.assertEqual(child['columns'][2]['not_null'], 1)
            self.assertEqual(child['columns'][3]['hidden'], 2)
            self.assertEqual([(key['source_column'], key['target_column']) for key in child['foreign_keys']],
                             [('a', 'a'), ('value', 'b')])
            self.assertEqual(child['foreign_keys'][0]['on_delete'], 'CASCADE')
            index = child['indexes'][0]
            self.assertEqual((index['is_unique'], index['partial']), (1, 1))
            self.assertEqual([(column['cid'], column['descending']) for column in index['columns']],
                             [(-2, 1), (1, 0)])
            self.assertEqual(history['status'], 'missing')
            self.assertFalse(revisions.parent.exists())
            output = json.dumps(data)
            self.assertNotIn('private application record', output)
            self.assertNotIn(temp, output)
