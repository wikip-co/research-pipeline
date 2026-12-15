"""Bind an approved edit to the source, plan, content revision and rendered patch."""

import hashlib
import json
import re


def manifest(packet, plan, base, diff):
    return {
        "doi": packet["doi"],
        "archive_sha256": packet["archive_sha256"],
        "base": base,
        "target": plan["target_path"],
        "plan_sha256": hashlib.sha256(json.dumps(plan, sort_keys=True).encode()).hexdigest(),
        "diff_sha256": hashlib.sha256(diff.encode()).hexdigest(),
    }


def only_copy_changed(before, after, url):
    if not re.fullmatch(r"https://drive[.]proton[.]me/urls/[A-Za-z0-9_-]+#[A-Za-z0-9_-]+", url):
        return False
    # The copy is the last line of the citation. Its predecessor regains a line break.
    marker = "<br>\n+**Copy:** [archive](" + url + ")"
    if after.count(marker) != 1:
        return False

    def body(diff):
        return re.sub(r"^@@ .*? @@$", "@@", diff, flags=re.M)

    return body(before) == body(after.replace(marker, ""))
