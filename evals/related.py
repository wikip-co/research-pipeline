"""Find additional local passages to inspect. Never changes selected evidence or approves a draft."""

import argparse
import os
from pathlib import Path

from editorial import load, write
from retrieval import REVISION, TextEncoder, lexical, passages


def related(folder, encoder, query=None):
    packet = load(folder / "packet.json")
    record = load(folder / "records.json") if (folder / "records.json").exists() else {}
    if record and record["archive_sha256"] != packet["archive_sha256"]:
        raise ValueError("Source mismatch")
    body = packet["body_markdown"]
    pool = passages(body, 75000)
    questions = (
        [query]
        if query
        else [
            r["intervention"] + " " + r["outcome"] for r in record.get("findings", [])
        ]
    )
    if (
        not pool
        or not questions
        or any(not q.strip() or len(q) > 512 for q in questions)
    ):
        raise ValueError(
            "Provide an intervention and outcome query, and a verified source with passages"
        )
    texts = [s["quote"] for s in pool]
    selected = [r["source"] for r in record.get("findings", [])]
    if any(body[s["start"] : s["end"]] != s["quote"] for s in selected):
        raise ValueError("Unverified selection")
    if encoder:
        vectors = encoder.encode(
            ["title: none | text: " + s for s in texts]
            + ["task: search result | query: " + q for q in questions]
        )
        vectors = encoder.torch.nn.functional.normalize(vectors[:, :512], dim=1)
    groups = []
    for j, q in enumerate(questions):
        scores = (vectors[: len(pool)] @ vectors[len(pool) + j]) if encoder else None
        order = (
            scores.argsort(descending=True).tolist() if encoder else lexical(q, texts)
        )
        hits = []
        for index in order:
            s = pool[index]
            if any(s["start"] < r["end"] and r["start"] < s["end"] for r in selected):
                continue
            if s["quote"] in (h["quote"] for h in hits):
                continue
            hits.append(s)
            if len(hits) == 5:
                break
        groups.append(dict(query=q, hits=hits))
    return dict(
        archive_sha256=packet["archive_sha256"],
        groups=groups,
        method="EmbeddingGemma Biomed 512" if encoder else "BM25",
        revision=REVISION if encoder else None,
    )


if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folders", nargs="+", type=Path)
    parser.add_argument("--query")
    parser.add_argument(
        "--embedding",
        action="store_true",
        help="Use the locally cached text model on CPU",
    )
    args = parser.parse_args()
    model = TextEncoder() if args.embedding else None
    for folder in args.folders:
        write(folder / "related.json", related(folder, model, args.query))
