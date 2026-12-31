"""Find additional local passages to inspect. Never changes selected evidence or approves a draft."""

import argparse
import hashlib
import json
import tempfile
import os
from pathlib import Path

from editorial import load, write
from retrieval import REVISION, TextEncoder, fuse, lexical, passages


def document_vectors(encoder, texts, archive, cache):
    """A private data-only cache. Bind the exact ordered inputs and encoder revision."""
    prompts = ["title: none | text: " + s for s in texts]
    if cache is not None:
        cache.mkdir(mode=0o700, parents=True, exist_ok=True)
        key = hashlib.sha256(
            json.dumps([REVISION, archive, "mean-bf16-512-v1", prompts]).encode()
        ).hexdigest()
        path = cache / (key + ".f32")
        expected = 32 + len(texts) * 512 * 4
        if path.is_file() and path.stat().st_size == expected:
            data = path.read_bytes()
            if data[:32] == hashlib.sha256(data[32:]).digest():
                vectors = encoder.torch.frombuffer(
                    bytearray(data[32:]), dtype=encoder.torch.float32
                ).reshape(len(texts), 512)
                if encoder.torch.isfinite(vectors).all():
                    return vectors, True
    vectors = encoder.torch.nn.functional.normalize(
        encoder.encode(prompts)[:, :512], dim=1
    )
    if cache is not None:
        data = vectors.contiguous().numpy().tobytes()
        with tempfile.NamedTemporaryFile(dir=cache, delete=False) as out:
            out.write(hashlib.sha256(data).digest() + data)
        os.replace(out.name, path)
    return vectors, False


def related(folder, encoder, query=None, cache=None, *, hybrid=False, sections=False):
    if hybrid and encoder is None:
        raise ValueError("Hybrid search requires embeddings")
    packet = load(folder / "packet.json")
    record = load(folder / "records.json") if (folder / "records.json").exists() else {}
    if record and record["archive_sha256"] != packet["archive_sha256"]:
        raise ValueError("Source mismatch")
    body = packet["body_markdown"]
    if sections:
        from statements import collect

        pool = list(collect((folder / "article.txt").read_text(), packet))
    else:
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
    cached = False
    if encoder:
        docs, cached = document_vectors(encoder, texts, packet["archive_sha256"], cache)
        queries = encoder.torch.nn.functional.normalize(
            encoder.encode(["task: search result | query: " + q for q in questions])[
                :, :512
            ],
            dim=1,
        )
    groups = []
    for j, q in enumerate(questions):
        scores = (docs @ queries[j]) if encoder else None
        order = (
            scores.argsort(descending=True).tolist() if encoder else lexical(q, texts)
        )
        if hybrid:
            order = fuse(lexical(q, texts), order)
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
        pool="sections" if sections else "ranked",
        cached=cached,
        method="BM25 + EmbeddingGemma Biomed 512"
        if hybrid
        else ("EmbeddingGemma Biomed 512" if encoder else "BM25"),
        revision=REVISION if encoder else None,
    )


if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folders", nargs="+", type=Path)
    parser.add_argument("--query")
    parser.add_argument(
        "--sections",
        action="store_true",
        help="Use section-aware passages from the matching article.txt",
    )
    ranker = parser.add_mutually_exclusive_group()
    ranker.add_argument(
        "--hybrid",
        action="store_true",
        help="Combine keyword and embedding ranks on CPU",
    )
    ranker.add_argument(
        "--embedding",
        action="store_true",
        help="Use the locally cached text model on CPU",
    )
    parser.add_argument("--index-dir", type=Path)
    parser.add_argument(
        "--out", type=Path, help="New output file for a single ad hoc search"
    )
    args = parser.parse_args()
    if args.out and len(args.folders) != 1:
        parser.error("Use one source for --out")
    if args.index_dir and not (args.embedding or args.hybrid):
        parser.error("--index-dir requires --embedding or --hybrid")
    model = TextEncoder() if args.embedding or args.hybrid else None
    for folder in args.folders:
        write(
            args.out or folder / "related.json",
            related(
                folder,
                model,
                args.query,
                args.index_dir,
                hybrid=args.hybrid,
                sections=args.sections,
            ),
        )
