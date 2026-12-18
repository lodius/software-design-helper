"""Explicitly saved local review reports and their provenance metadata."""

import json
from contextlib import closing

from knowledge import connect as connect_database
from review_engine import ReviewError, render_markdown


MAX_SAVED_REPORT_BYTES = 1_400_000
DISPOSITIONS = {"open", "accepted", "resolved", "rejected", "deferred"}


def connect_history():
    db = connect_database()
    db.execute("""CREATE TABLE IF NOT EXISTS reviews (
        id INTEGER PRIMARY KEY AUTOINCREMENT, model TEXT NOT NULL,
        scope_count INTEGER NOT NULL, total_identified INTEGER NOT NULL,
        report_json TEXT NOT NULL,
        saved_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)""")
    return db


def validate_report(report):
    if (
        not isinstance(report, dict)
        or type(report.get("schema_version")) is not int
        or report["schema_version"] not in (1, 2)
    ):
        raise ReviewError("Unsupported review JSON.")
    for key in ("created_at", "model"):
        if not isinstance(report.get(key), str) or not report[key].strip():
            raise ReviewError("Review JSON is missing a valid '{}' field.".format(key))
    for key in ("options", "scope", "unreviewed_ids", "documents", "coverage", "findings"):
        expected = dict if key == "options" else list
        if not isinstance(report.get(key), expected):
            raise ReviewError("Review JSON must contain a valid '{}' field.".format(key))
    if type(report.get("total_identified")) is not int or report["total_identified"] < 0:
        raise ReviewError("Review JSON has an invalid total_identified value.")

    for document in report["documents"]:
        if not isinstance(document, dict) or not all(
            isinstance(document.get(key), str) for key in ("name", "sha256")
        ):
            raise ReviewError("Review JSON contains an invalid document entry.")
    for item in report["scope"]:
        if not isinstance(item, dict) or not isinstance(item.get("id"), str) or type(item.get("line")) is not int:
            raise ReviewError("Review JSON contains an invalid scope entry.")
    for item in report["coverage"]:
        if not isinstance(item, dict) or not all(
            isinstance(item.get(key), str) for key in ("requirement_id", "result", "reason")
        ):
            raise ReviewError("Review JSON contains an invalid coverage entry.")
    for item in report["findings"]:
        if not isinstance(item, dict) or not all(
            isinstance(item.get(key), str)
            for key in ("id", "requirement_id", "severity", "confidence", "criterion",
                        "issue", "consequence", "recommendation", "status")
        ):
            raise ReviewError("Review JSON contains an invalid finding.")
        if item["status"] not in DISPOSITIONS or not isinstance(item.get("evidence"), list):
            raise ReviewError("Review JSON contains an invalid finding disposition or evidence.")
        for evidence in item["evidence"]:
            if not isinstance(evidence, dict) or not isinstance(evidence.get("source"), str) or any(
                type(evidence.get(key)) is not int for key in ("line_start", "line_end")
            ):
                raise ReviewError("Review JSON contains an invalid evidence citation.")
    render_markdown(report)
    set_findings = report.get("set_findings", [])
    if not isinstance(set_findings, list) or not isinstance(report.get("set_analysis", False), bool):
        raise ReviewError("Review JSON contains invalid set-level analysis data.")
    for item in set_findings:
        if not isinstance(item, dict) or not all(
            isinstance(item.get(key), str)
            for key in ("id", "category", "severity", "confidence", "issue", "consequence", "recommendation", "status")
        ) or item["status"] not in DISPOSITIONS or not isinstance(item.get("requirement_ids"), list) or not all(
            isinstance(ref, str) for ref in item["requirement_ids"]
        ) or not isinstance(item.get("evidence"), list) or not all(
            isinstance(e, dict) and isinstance(e.get("source"), str)
            and type(e.get("line_start")) is int and type(e.get("line_end")) is int
            for e in item["evidence"]
        ):
            raise ReviewError("Review JSON contains an invalid set-level finding.")
    encoded = json.dumps(report, ensure_ascii=False, separators=(",", ":"))
    if len(encoded.encode("utf-8")) > MAX_SAVED_REPORT_BYTES:
        raise ReviewError("Review JSON exceeds the 1.4 MB local history limit.")
    return encoded


def save_review(report):
    encoded = validate_report(report)
    with closing(connect_history()) as db, db:
        cursor = db.execute(
            "INSERT INTO reviews(model,scope_count,total_identified,report_json) VALUES (?,?,?,?)",
            (report["model"], len(report["scope"]), report["total_identified"], encoded),
        )
        review_id = cursor.lastrowid
    return {"id": review_id}


def list_reviews():
    with closing(connect_history()) as db:
        rows = db.execute(
            "SELECT id, saved_at, model, scope_count, total_identified FROM reviews ORDER BY id DESC"
        ).fetchall()
    return [{
        "id": review_id,
        "saved_at": saved_at,
        "model": model,
        "scope_count": scope_count,
        "total_identified": total_identified,
    } for review_id, saved_at, model, scope_count, total_identified in rows]


def load_review(review_id):
    if type(review_id) is not int or review_id <= 0:
        raise ReviewError("Select a valid saved review.")
    with closing(connect_history()) as db:
        row = db.execute("SELECT report_json FROM reviews WHERE id=?", (review_id,)).fetchone()
    if row is None:
        raise ReviewError("Saved review not found.")
    return json.loads(row[0])


def delete_review(review_id):
    if type(review_id) is not int or review_id <= 0:
        raise ReviewError("Select a valid saved review.")
    with closing(connect_history()) as db, db:
        cursor = db.execute("DELETE FROM reviews WHERE id=?", (review_id,))
        if cursor.rowcount == 0:
            raise ReviewError("Saved review not found.")
