"""Local, project-scoped document snapshots and lexical retrieval."""

import re
import sqlite3
import os
from contextlib import closing
from pathlib import Path

from review_engine import ReviewError, get_document


DATABASE = Path(__file__).resolve().parent / "data" / "knowledge.sqlite3"
MAX_KNOWLEDGE_DOCUMENT = 250_000
STOP_WORDS = set("the and that this with from into when then have shall must system user current define using while where which their will does each only more than other".split())


def project_name(value):
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9 _.-]{0,79}", value):
        raise ReviewError("Project name must be 1-80 letters, numbers, spaces, dots, underscores or hyphens.")
    return value


def connect():
    DATABASE.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    if not DATABASE.exists():
        try:
            fd = os.open(str(DATABASE), os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        except FileExistsError:
            pass
        else:
            os.close(fd)
    connection = sqlite3.connect(str(DATABASE))
    connection.execute("""CREATE TABLE IF NOT EXISTS documents (
        id INTEGER PRIMARY KEY AUTOINCREMENT, project TEXT NOT NULL, name TEXT NOT NULL,
        sha256 TEXT NOT NULL, text TEXT NOT NULL, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
        UNIQUE(project, name, sha256))""")
    return connection


def add_documents(project, values):
    project = project_name(project)
    if not isinstance(values, list) or not 1 <= len(values) <= 20:
        raise ReviewError("Select between one and 20 knowledge files.")
    documents = [get_document(value, "Knowledge file", MAX_KNOWLEDGE_DOCUMENT) for value in values]
    with closing(connect()) as db, db:
        db.executemany("INSERT OR IGNORE INTO documents(project,name,sha256,text) VALUES (?,?,?,?)",
                       [(project, d["name"], d["sha256"], d["text"]) for d in documents])
    return list_documents(project)


def list_documents(project):
    project = project_name(project)
    with closing(connect()) as db:
        rows = db.execute("""SELECT id,name,sha256,created_at FROM documents
            WHERE project=? ORDER BY id""", (project,)).fetchall()
    counts, documents = {}, []
    for doc_id, name, digest, created_at in rows:
        counts[name] = counts.get(name, 0) + 1
        documents.append({"id": doc_id, "name": name, "sha256": digest, "created_at": created_at, "version": counts[name]})
    for doc in documents:
        doc["current"] = doc["version"] == counts[doc["name"]]
    return documents[::-1]


def delete_documents(project, ids):
    project = project_name(project)
    if not isinstance(ids, list) or not 1 <= len(ids) <= 100 or any(type(i) is not int or i <= 0 for i in ids) or len(set(ids)) != len(ids):
        raise ReviewError("Select between one and 100 distinct knowledge versions to delete.")
    with closing(connect()) as db, db:
        found = db.execute("SELECT COUNT(*) FROM documents WHERE project=? AND id IN ({})".format(",".join("?" for _ in ids)),
                           [project] + ids).fetchone()[0]
        if found != len(ids):
            raise ReviewError("A selected knowledge version is missing or belongs to another project.")
        db.execute("DELETE FROM documents WHERE project=? AND id IN ({})".format(",".join("?" for _ in ids)), [project] + ids)
    return list_documents(project)


def load_documents(project, selected):
    project = project_name(project)
    if not isinstance(selected, list) or len(selected) > 20 or any(type(i) is not int or i <= 0 for i in selected) or len(set(selected)) != len(selected):
        raise ReviewError("Select up to 20 distinct knowledge versions.")
    if not selected:
        return []
    with closing(connect()) as db:
        rows = db.execute(
            "SELECT id,name,sha256,text FROM documents WHERE project=? AND id IN ({})".format(",".join("?" for _ in selected)),
            [project] + selected,
        ).fetchall()
    if len(rows) != len(selected):
        raise ReviewError("A selected knowledge version is missing or belongs to another project.")
    return [{"name": "KB:{}:{}@{}".format(project, name, digest), "sha256": digest, "text": text}
            for _, name, digest, text in rows]


def retrieve(documents, entries, max_chunks=4):
    tokens = set(re.findall(r"[a-z0-9_]{3,}", " ".join(entry["text"] for entry in entries).lower())) - STOP_WORDS
    candidates = []
    for doc in documents:
        lines = doc["text"].splitlines()
        for offset in range(0, len(lines), 15):
            chunk = lines[offset:offset + 15]
            chunk_tokens = set(re.findall(r"[a-z0-9_]{3,}", "\n".join(chunk).lower())) - STOP_WORDS
            score = len(tokens & chunk_tokens)
            if score:
                candidates.append((score, doc["name"], offset, chunk))
    candidates.sort(key=lambda item: (-item[0], item[1], item[2]))
    return [{"source": name, "line_start": offset + 1, "line_end": offset + len(lines),
             "text": "\n".join("{}: {}".format(offset + i, line) for i, line in enumerate(lines, 1))}
            for _, name, offset, lines in candidates[:max_chunks]]
