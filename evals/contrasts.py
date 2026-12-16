"""Synthetic paired support stress tests. No medical results or citations."""
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "lib"))
from decisions import decision, SUPPORT
from triage import BACKENDS

CASES = [
    ("time", "At week four, but not week two, scores improved relative to placebo.", "Scores improved versus placebo at week four.", "Scores improved versus placebo at week two."),
    ("species", "The intervention reduced swelling in mice.", "Swelling decreased in treated mice.", "Swelling decreased in treated patients."),
    ("null", "The difference from control was not statistically significant.", "No significant difference was found versus control.", "The treatment was equivalent to control."),
    ("comparator", "The score fell from baseline in both groups, with no significant between-group difference.", "Both groups improved from baseline, with no significant difference between groups.", "The intervention lowered scores significantly more than placebo."),
    ("interval", "The mean difference in score was 3 (95% CI 1 to 5).", "The score difference was 3 (95% CI 1 to 5).", "The score difference was 3 (95% CI 1 to 6)."),
    ("unit", "The distance increased by 5 cm.", "Distance rose by 5 cm.", "Distance rose by 5 mm."),
    ("safety", "Two trials did not report adverse events.", "Adverse event reporting was absent in two trials.", "No adverse events occurred in either trial."),
    ("subgroup", "There was a significant reduction among men but not women. Interaction was not tested.", "A significant reduction was found only among men, with no interaction test.", "The reduction was significantly greater among men than women."),
    ("certainty", "The review rated evidence for improvement as low certainty.", "Evidence for improvement was of low certainty.", "Evidence for improvement was of moderate certainty."),
    ("preparation", "A mixture of A and B improved the score compared with placebo.", "A and B together improved scores versus placebo.", "A alone improved scores versus placebo."),
    ("endpoint", "Pain improved, while mobility was unchanged.", "Mobility remained unchanged despite less pain.", "Pain and mobility both improved."),
    ("direction", "Mean scores decreased from 6 to 3.", "Mean scores dropped by three points.", "Mean scores rose by three points."),
]


def main(backend):
    for key, quote, good, bad in CASES:
        for truth, text in [(True, good), (False, bad)]:
            answer = decision(f"Claim: {text}\nEvidence: {quote}", SUPPORT, port=BACKENDS[backend][0])
            print(json.dumps(dict(case=key, expected=truth, accepted=answer["p"] >= .5,
                                  backend=backend, **answer)), flush=True)


if __name__ == "__main__":
    main(sys.argv[1])
