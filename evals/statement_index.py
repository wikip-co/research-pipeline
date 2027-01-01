"""Disposable private mirror of verified desk choices. No live writes or publication."""

import argparse
import hashlib
import json
import os
import re
from itertools import combinations
import sqlite3
from contextlib import closing
from pathlib import Path

from paired_statements import verified
import topic_paths


def pack(obj):
    return json.dumps(obj, sort_keys=True, ensure_ascii=False, allow_nan=False)


def fingerprint(obj):
    return hashlib.sha256(pack(obj).encode()).hexdigest()


def read_desk(path, *, only_kept=False, errors=None):
    """One read-only snapshot. Verify the referenced packets before accepting any edits.

    When only_kept=True, extracts with no latest keep decision are skipped so an
    unrelated broken/moved zero-keep sample does not block composition.
    When errors is a list, per-source verification failures are appended to it
    instead of aborting healthy sources.
    """
    bundles = []
    with closing(
        sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)
    ) as desk:
        desk.execute("PRAGMA trusted_schema=OFF")
        desk.execute("BEGIN")
        for card, raw in desk.execute("SELECT card,doc FROM extracts ORDER BY card"):
            history = [
                (v, i, json.loads(data), created)
                for v, i, data, created in desk.execute(
                    "SELECT id,ordinal,data,created FROM statement_edits WHERE card=? ORDER BY id",
                    (card,),
                )
            ]
            if only_kept:
                latest = {}
                for v, i, data, _ in history:
                    latest[i] = data
                if not any(d.get("choice") == "keep" for d in latest.values()):
                    continue
            if card < 0:
                row = desk.execute(
                    "SELECT path,NULL FROM samples WHERE id=?", (-card,)
                ).fetchone()
            else:
                row = desk.execute(
                    "SELECT path,digest FROM cards WHERE id=?", (card,)
                ).fetchone()
            if not row:
                if errors is not None:
                    errors.append({"card": card, "error": "Orphaned extract"})
                    continue
                raise ValueError("Orphaned extract")
            folder = Path(row[0])
            doc = json.loads(raw)
            try:
                packet = verified(folder, doc)
                if card >= 0 and row[1] != doc["digest"]:
                    raise ValueError("Changed card digest")
                receipt = json.loads((folder / "verify.json").read_bytes())["result"]
            except Exception as exc:  # noqa: BLE001
                if errors is not None:
                    errors.append(
                        {
                            "card": card,
                            "doi": doc.get("doi", ""),
                            "error": str(exc) or type(exc).__name__,
                        }
                    )
                    continue
                raise
            bundles.append(
                (
                    card,
                    doc,
                    packet["title"],
                    receipt.get("coverage", packet.get("coverage")),
                    history,
                )
            )
        if not only_kept and errors is None and (
            sum(len(b[4]) for b in bundles)
            != desk.execute("SELECT count(*) FROM statement_edits").fetchone()[0]
        ):
            raise ValueError("Orphaned edit")
    return bundles


def initialize(db):
    db.executescript("""
    CREATE TABLE IF NOT EXISTS sources(card INTEGER PRIMARY KEY, binding TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS events(version INTEGER PRIMARY KEY,card INTEGER,ordinal INTEGER,fields TEXT,created REAL);
    CREATE TABLE IF NOT EXISTS items(card INTEGER,ordinal INTEGER,version INTEGER,subject TEXT,topic TEXT,record TEXT,
        PRIMARY KEY(card,ordinal));
    CREATE INDEX IF NOT EXISTS by_subject ON items(subject,topic);
    CREATE INDEX IF NOT EXISTS by_topic ON items(topic);
    """)


def apply(record, version, fields):
    if fields.get("choice") not in ("keep", "pending", "skip"):
        raise ValueError("Unknown decision")
    if not all(
        isinstance(fields.get(k), str) and fields[k].strip()
        for k in ("subject", "topic", "text")
    ):
        raise ValueError("Missing editorial fields")
    topic_paths.normalize(
        fields.get("topic_parents", record.get("topic_parents", [])), fields["topic"]
    )
    return (
        record
        | {
            k: fields[k]
            for k in (
                "text",
                "topic",
                "topic_parents",
                "subject",
                "kind",
                "choice",
                "destination",
            )
            if k in fields
        }
        | {"version": version}
    )


def insert(db, record):
    db.execute(
        "INSERT OR REPLACE INTO items VALUES(?,?,?,?,?,?)",
        (
            record["card"],
            record["ordinal"],
            record["version"],
            record["subject"].strip().casefold(),
            record["topic"].strip().casefold(),
            pack(record),
        ),
    )


def replay(db, bundles):
    with db:
        db.execute("BEGIN IMMEDIATE")
        for card, doc, title, coverage, history in bundles:
            binding = fingerprint([doc, title, coverage])
            row = db.execute(
                "SELECT binding FROM sources WHERE card=?", (card,)
            ).fetchone()
            if row and row[0] != binding:
                raise ValueError("Changed source")
            if not row:
                db.execute("INSERT INTO sources VALUES(?,?)", (card, binding))
                for i, item in enumerate(doc["items"]):
                    insert(
                        db,
                        item
                        | {
                            "card": card,
                            "ordinal": i,
                            "version": 0,
                            "choice": "pending",
                            "digest": doc["digest"],
                            "doi": doc["doi"],
                            "sha256": doc["sha256"],
                            "coverage": coverage,
                            "title": title,
                        },
                    )
            previous = list(
                db.execute(
                    "SELECT version,ordinal,fields,created FROM events WHERE card=? ORDER BY version",
                    (card,),
                )
            )
            incoming = [(v, i, pack(data), t) for v, i, data, t in history]
            if previous != incoming[: len(previous)]:
                raise ValueError("History differs")
            for v, i, fields, t in incoming[len(previous) :]:
                old = db.execute(
                    "SELECT record FROM items WHERE card=? AND ordinal=?", (card, i)
                ).fetchone()
                if not old or json.loads(old[0])["version"] >= v:
                    raise ValueError("Invalid edit")
                db.execute(
                    "INSERT INTO events VALUES(?,?,?,?,?)", (v, card, i, fields, t)
                )
                insert(db, apply(json.loads(old[0]), v, json.loads(fields)))


def save(db, card, ordinal, expected, fields):
    """Exercise optimistic concurrency on the disposable copy only."""
    with db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute(
            "SELECT version,record FROM items WHERE card=? AND ordinal=?",
            (card, ordinal),
        ).fetchone()
        if not row or row[0] != expected:
            raise ValueError("Stale save")
        v = db.execute(
            "INSERT INTO events(card,ordinal,fields,created) VALUES(?,?,?,unixepoch())",
            (card, ordinal, pack(fields)),
        ).lastrowid
        insert(db, apply(json.loads(row[1]), v, fields))
        return v


def records(db, subject=None, topic=None):
    args = {
        k: v.strip().casefold()
        for k, v in (("subject", subject), ("topic", topic))
        if v is not None
    }
    where = " AND ".join(k + "=?" for k in args) or "1"
    return [
        json.loads(r[0])
        for r in db.execute(
            "SELECT record FROM items WHERE " + where + " ORDER BY card,ordinal",
            list(args.values()),
        )
    ]


def heading(topic):
    """Normalize only reversible label variants. Keep all qualifiers and item labels."""
    match = re.fullmatch(r"(sensitivity|response|resistance) to ([a-z]+)", topic)
    return f"{match[2]} {match[1]}" if match else topic


def nearby(subjects, encode, limit=5):
    """Surface similar labels within a subject. Similarity cannot establish equivalence."""
    from math import hypot, sumprod

    labels = sorted(
        {label for topics in subjects.values() if len(topics) > 1 for label in topics}
    )
    if not labels:
        return {}
    vectors = encode(["title: none | text: " + label for label in labels])
    by_label = {}
    for label, vector in zip(labels, vectors, strict=True):
        vector = list(map(float, vector))
        length = hypot(*vector)
        if not 0 < length < float("inf"):
            raise ValueError("Invalid embedding")
        by_label[label] = [v / length for v in vector]
    result = {}
    for subject, topics in subjects.items():
        if len(topics) < 2:
            continue
        pairs = sorted(
            (sumprod(by_label[a], by_label[b]), a, b)
            for a, b in combinations(sorted(topics), 2)
        )
        result[subject] = [
            dict(left=a, right=b, similarity=round(score, 5))
            for score, a, b in reversed(pairs[-limit:])
        ]
    return result


def outlines(rows, proposals=False, *, group=False):
    """Use identical evidence in both layouts. Never collapse conflicting statements."""
    papers, subjects = {}, {}
    for item in rows:
        if item["choice"] != "keep" and not (proposals and item["choice"] == "pending"):
            continue
        subject = item["subject"].strip().casefold()
        *parents, topic = [label.casefold() for label in topic_paths.path(item)]
        if group:
            topic = heading(topic)
        topic = " › ".join([*parents, topic])
        papers.setdefault(item["doi"], []).append(item)
        subjects.setdefault(subject, {}).setdefault(topic, []).append(item)
    return {"by_paper": papers, "by_subject": subjects}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("desk", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument(
        "--include-pending", action="store_true", help="Diagnostic outlines only"
    )
    parser.add_argument(
        "--group-topics",
        action="store_true",
        help="Group reversible heading variants while retaining every record",
    )
    parser.add_argument(
        "--suggest-topics",
        action="store_true",
        help="Suggest pairs using the cached biomedical encoder on CPU",
    )
    args = parser.parse_args()
    os.umask(0o077)
    bundles = read_desk(args.desk)
    args.output.mkdir(mode=0o700)
    with closing(sqlite3.connect(args.output / "index.db")) as db:
        initialize(db)
        replay(db, bundles)
        first = records(db)
        replay(db, bundles)
        if records(db) != first:
            raise ValueError("Replay changed the index")
        views = outlines(first, args.include_pending, group=args.group_topics)
        if args.suggest_topics:
            from retrieval import TextEncoder

            pairs = nearby(views["by_subject"], TextEncoder().encode)
            (args.output / "suggestions.json").write_text(pack(pairs))
        (args.output / "outlines.json").write_text(pack(views))
        print(
            pack(
                {
                    "sources": len(bundles),
                    "suggestions": len(first),
                    "events": sum(len(b[-1]) for b in bundles),
                    "papers": len(views["by_paper"]),
                    "subjects": len(views["by_subject"]),
                }
            )
        )


if __name__ == "__main__":
    main()
