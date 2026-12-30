"""Local user tours and versioned, reproducible grouping snapshots."""

import json
import sqlite3
from contextlib import closing, contextmanager
from pathlib import Path

from .findspots import archive_writer


SCHEMA = """
BEGIN;
CREATE TABLE IF NOT EXISTS tours (id INTEGER PRIMARY KEY, name TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS tour_members (
    sha256 TEXT PRIMARY KEY, tour_id INTEGER NOT NULL REFERENCES tours(id)
);
CREATE TABLE IF NOT EXISTS analysis_runs (
    id INTEGER PRIMARY KEY, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    version INTEGER NOT NULL, parameters TEXT NOT NULL, elapsed_ms INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS analyzed_groups (
    run_id INTEGER NOT NULL REFERENCES analysis_runs(id), kind TEXT NOT NULL, group_key TEXT NOT NULL,
    PRIMARY KEY (run_id, kind, group_key)
);
CREATE TABLE IF NOT EXISTS analyzed_members (
    run_id INTEGER NOT NULL, kind TEXT NOT NULL, group_key TEXT NOT NULL, position INTEGER NOT NULL,
    sha256 TEXT NOT NULL,
    PRIMARY KEY (run_id, kind, group_key, position),
    FOREIGN KEY (run_id, kind, group_key) REFERENCES analyzed_groups(run_id, kind, group_key)
);
COMMIT;
"""


def group_path(index_path):
    path = Path(index_path).resolve()
    return path.with_suffix(path.suffix + '.groups.sqlite')


@contextmanager
def read_groups(index_path):
    path = group_path(index_path)
    if not path.is_file():
        yield None
        return
    with closing(sqlite3.connect(path.as_uri() + '?mode=ro', uri=True)) as reader:
        reader.execute('BEGIN')
        ready = reader.execute("SELECT 1 FROM sqlite_schema WHERE name='tour_members'").fetchone()
        yield reader if ready else None


@contextmanager
def write_groups(db, index_path):
    with closing(archive_writer(db, index_path, group_path(index_path), SCHEMA)) as writer, writer:
        writer.execute('BEGIN IMMEDIATE')
        yield writer


def saved_tours(reader):
    if reader is None:
        return {}, {}
    names = {f'saved-{tour_id}': name for tour_id, name in reader.execute('SELECT id,name FROM tours')}
    members = {sha: f'saved-{tour_id}' for sha, tour_id in reader.execute('SELECT sha256,tour_id FROM tour_members')}
    return names, members


def save_run(db, index_path, version, parameters, elapsed_ms, series, tours):
    with write_groups(db, index_path) as writer:
        run = writer.execute('INSERT INTO analysis_runs(version,parameters,elapsed_ms) VALUES(?,?,?)',
                             (version, json.dumps(parameters, sort_keys=True), elapsed_ms)).lastrowid
        for kind, groups in (('series', series), ('tour', tours)):
            writer.executemany('INSERT INTO analyzed_groups VALUES(?,?,?)',
                               ((run, kind, key) for key in groups))
            writer.executemany('INSERT INTO analyzed_members VALUES(?,?,?,?,?)', (
                (run, kind, key, position, sha)
                for key, members in groups.items() for position, sha in enumerate(members)
            ))
        return run


def latest_run(index_path):
    with read_groups(index_path) as reader:
        if reader is None:
            return None
        run = reader.execute('SELECT id,created_at,version,parameters,elapsed_ms FROM analysis_runs ORDER BY id DESC LIMIT 1').fetchone()
        if run is None:
            return None
        key, created, version, parameters, milliseconds = run
        counts = dict(reader.execute('SELECT kind,count(*) FROM analyzed_groups WHERE run_id=? GROUP BY kind', (key,)))
        return {'id': key, 'created_at': created, 'version': version, 'parameters': json.loads(parameters),
                'elapsed_ms': milliseconds, 'series': counts.get('series', 0), 'tours': counts.get('tour', 0)}
