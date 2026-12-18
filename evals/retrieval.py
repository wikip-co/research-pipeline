"""Local passage retrieval evaluation. Previous selections are weak labels, never approvals."""

import argparse
import json
import math
import os
import re
import sys
import time
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "lib"))
from findings import passages

MODEL = "google/embeddinggemma-biomed"
REVISION = "a25d1dc4e8aa30d1c18f0dec5562e8fdeb08ef56"


class TextEncoder:
    def __init__(self, threads=4):
        import torch
        from transformers import AutoConfig, AutoModel, AutoTokenizer

        self.torch = torch
        torch.set_num_threads(threads)
        options = dict(
            revision=REVISION, local_files_only=True, trust_remote_code=False
        )
        config = AutoConfig.from_pretrained(MODEL, **options)
        config.vision_config = config.audio_config = None
        self.tokenizer = AutoTokenizer.from_pretrained(MODEL, **options)
        self.model = AutoModel.from_pretrained(
            MODEL, config=config, dtype=torch.bfloat16, **options
        ).eval()

    def encode(self, texts):
        """Mean pool non-padding projections including prompts. Normalize after truncation."""
        torch = self.torch
        order = sorted(range(len(texts)), key=lambda i: len(texts[i]))
        result = torch.empty(len(order), 768)
        with torch.inference_mode():
            for start in range(0, len(order), 12):
                ids = order[start : start + 12]
                data = self.tokenizer(
                    [texts[i] for i in ids],
                    return_tensors="pt",
                    padding=True,
                    truncation=True,
                    max_length=1024,
                    return_token_type_ids=False,
                )
                hidden = self.model(**data).last_hidden_state.float()
                mask = data.attention_mask.unsqueeze(-1)
                result[ids] = (hidden * mask).sum(1) / mask.sum(1).clamp(min=1)
        if not torch.isfinite(result).all() or (result.norm(dim=1) == 0).any():
            raise ValueError("Invalid projection")
        return result


def lexical(query, docs):
    def tokens(s):
        return re.findall(r"\w+", s.casefold())

    data = [Counter(tokens(doc)) for doc in docs]
    freq = Counter(term for d in data for term in d)
    avg = sum(d.total() for d in data) / len(data) or 1
    weights = {
        k: math.log((len(docs) + 1) / (freq[k] + 0.5)) for k in set(tokens(query))
    }
    scores = [
        sum(
            w * d[t] * 2.2 / (d[t] + 1.2 * (0.25 + 0.75 * d.total() / avg))
            for t, w in weights.items()
        )
        for d in data
    ]
    return sorted(range(len(data)), key=lambda i: -scores[i])


def fuse(first, second):
    score = Counter()
    for ranking in (first, second):
        for rank, i in enumerate(ranking, 1):
            score[i] += 1 / (20 + rank)
    return sorted(score, key=lambda i: -score[i])


def compare(folder, encoder):
    packet = json.loads((folder / "packet.json").read_text())
    record = json.loads((folder / "records.json").read_text())
    if packet["archive_sha256"] != record["archive_sha256"]:
        raise ValueError("Mismatched packet")
    body = packet["body_markdown"]
    pool = passages(body, 75000)
    if len(pool) < 6:
        return
    docs = [s["quote"] for s in pool]
    questions = []
    for r in record["findings"]:
        source = r["source"]
        if body[source["start"] : source["end"]] != source["quote"]:
            raise ValueError("Changed source")
        answers = [i for i, s in enumerate(pool) if s["start"] == source["start"]]
        if not answers:
            raise ValueError("Selected passage outside comparison pool")
        questions.append(("endpoint", r["intervention"] + " " + r["outcome"], answers))
    questions.append(
        ("title", packet["title"], [a for _, _, ids in questions for a in ids])
    )
    start = time.monotonic()
    texts = ["title: none | text: " + s for s in docs] + [
        "task: search result | query: " + q for _, q, _ in questions
    ]
    vectors = encoder.encode(texts)
    seconds = time.monotonic() - start
    ranks = []
    for j, (kind, query, answers) in enumerate(questions):
        bm = lexical(query, docs)
        orders = {"bm25": bm}
        for dim in (768, 512, 256):
            v = encoder.torch.nn.functional.normalize(vectors[:, :dim], dim=1)
            dense = (
                (v[: len(docs)] @ v[len(docs) + j]).argsort(descending=True).tolist()
            )
            orders[str(dim)] = dense
            orders["hybrid" + str(dim)] = fuse(bm, dense)
        ranks.append(
            dict(
                kind=kind,
                ranks={
                    k: min(order.index(i) + 1 for i in answers)
                    for k, order in orders.items()
                },
            )
        )
    return dict(count=len(docs), seconds=round(seconds, 4), queries=ranks)


def summary(rows):
    result = {}
    for kind in ("endpoint", "title"):
        data = [q["ranks"] for r in rows for q in r["queries"] if q["kind"] == kind]
        if data:
            result[kind] = {
                k: dict(
                    n=len(data),
                    top1=sum(r[k] == 1 for r in data),
                    top5=sum(r[k] <= 5 for r in data),
                    mrr=round(sum(1 / r[k] for r in data) / len(data), 3),
                )
                for k in data[0]
            }
    return result


if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folders", type=Path, nargs="+")
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    begin = time.monotonic()
    encoder = TextEncoder()
    rows = []
    with args.out.open("x") as out:
        for i, folder in enumerate(args.folders):
            row = compare(folder, encoder)
            if row:
                rows.append(row)
                print(json.dumps(dict(index=i, **row)), file=out, flush=True)
    print(
        json.dumps(
            dict(
                revision=REVISION,
                cases=len(rows),
                seconds=time.monotonic() - begin,
                documents=sum(r["count"] for r in rows),
                summary=summary(rows),
            )
        )
    )
