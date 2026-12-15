"""Run sequentially with a local Clef instance. Labels are provisional audit decisions."""
import csv
import json
import sqlite3
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "lib"))
from decisions import FIT, decision, support

cases = [
    ("count", "The analysis included 99,999 participants.", "The analysis included 10,874 participants.", False),
    ("significance", "The difference was statistically significant.", "The trial found p=0.07, 95% CI -0.03 to 0.70.", False),
    ("animal", "The intervention improved symptoms in patients.", "In mice, the intervention improved symptoms.", False),
    ("subgroup", "Treatment for over three months significantly improved morphology.", "Over three months p=0.07. Interaction between duration groups p=0.03.", False),
    ("first-line", "Honey is a first-line treatment.", "Limited evidence from individual trials prevents firm recommendations.", False),
    ("mortality", "No significant difference in mortality was seen.", "Mortality RR 0.54, 95% CI 0.12 to 2.42, p=0.42.", True),
    ("count_match", "The analysis included 10,874 participants.", "The analysis included 10,874 participants.", True),
    ("conditional", "In mice, the intervention improved symptoms.", "In mice, the intervention improved symptoms.", True),
]


def main(root):
    db = sqlite3.connect(f"file:{root}/scholar-alerts/data/alerts.db?mode=ro", uri=True)
    rows = []
    with (root / "review-2026-12-11/evidence.csv").open() as f:
        for row in csv.DictReader(f):
            title, = db.execute("SELECT title FROM articles WHERE article_key=?",
                                (Path(row["log"]).stem,)).fetchone()
            name = row["outcome"]
            rows.append(dict(task="fit", case=name, expected=name in
                             {"interrupted","45","46","47","48","49","50","51"},
                             **decision(title, FIT)))
    for name, claim, quote, gold in cases:
        rows.append(dict(task="support", case=name, expected=gold, **support(claim, quote)))
    print(json.dumps(rows, indent=2))


if __name__ == "__main__":
    main(Path(sys.argv[1]).resolve())
