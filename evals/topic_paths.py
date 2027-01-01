"""Heading paths for private outlines. A path does not choose a page or approve a claim."""

import re


def normalize(parents, topic):
    if (
        not isinstance(parents, list)
        or len(parents) > 3
        or not all(isinstance(label, str) for label in parents)
    ):
        raise ValueError("Use at most three parent headings.")
    labels = [" ".join(label.split()) for label in [*parents, topic]]
    if not all(0 < len(label) <= 120 for label in labels):
        raise ValueError("Use nonempty headings of at most 120 characters.")
    if len({label.casefold() for label in labels}) != len(labels):
        raise ValueError("Use each heading only once in a path.")
    return labels


def path(item):
    return normalize(item.get("topic_parents", []), item["topic"])


def outline(entries):
    """Group siblings in encounter order. A node may have statements and children."""
    tree = {}
    for labels, value in entries:
        level = tree
        for label in labels:
            title, values, level = level.setdefault(label.casefold(), (label, [], {}))
        values.append(value)

    def walk(nodes, depth):
        for label, values, children in nodes.values():
            yield depth, label, values
            yield from walk(children, depth + 1)

    yield from walk(tree, 0)


def suggest(title, item):
    """Reading cues only. Require both the study context and the local evidence."""
    evidence = item["quote"]
    context = title + " " + evidence
    parents = []
    if re.search(r"\b(?:hypoxi[ac]|oxygen deprivation)\b", evidence, re.I):
        if re.search(
            r"\b(?:brain injury|neuronal damage|nerve damage|neural injury)\b",
            context,
            re.I,
        ):
            parents.append("Nerve damage")
        parents.append("Oxygen deprivation")
    elif re.search(
        r"\b(?:blood pressure|systolic pressure|diastolic pressure)\b", evidence, re.I
    ):
        parents = ["Cardiovascular health", "Blood pressure"]
    elif re.search(
        r"\b(?:blood glucose|insulin sensitivity|glycemic control)\b", evidence, re.I
    ):
        parents = ["Metabolic health", "Blood sugar"]
    elif re.search(r"\b(?:cancer cells?|tumou?rs?)\b", evidence, re.I):
        parents = ["Cancer research"]
    return [label for label in parents if label.casefold() != item["topic"].casefold()]
