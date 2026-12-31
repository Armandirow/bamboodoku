"""What each series should have on the server, as chosen on the status page."""

import json
import math
import os

# what a series does until someone touches its settings
DEFAULT = {
    "enabled": True,
    "from": None,  # no bound on either side means every chapter
    "to": None,
    "new": True,
    "boundary": None,  # chapters numbered above it are new ones
    "removed": [],  # chapter ids deleted on the page, never taken again
}


def rule_for(rules, key, boundary):
    rule = rules.get(key) or DEFAULT
    return rule if rule["boundary"] is not None else rule | {"boundary": boundary}


def in_range(rule, number):
    if not rule["enabled"]:
        return False
    low, high = rule["from"], rule["to"]
    if low is None and high is None:
        return True
    # a chapter without a number is below zero and in no range
    return number >= (low or 0) and (high is None or number <= high)


def is_new(rule, number):
    return rule["boundary"] is not None and number > rule["boundary"]


def wanted(rule, chapter):
    if chapter["id"] in rule["removed"]:
        return False
    number = chapter["chapterNumber"]
    return rule["new"] if is_new(rule, number) else in_range(rule, number)


def locked(rule, number):
    """A chapter that cannot be deleted."""
    return in_range(rule, number)


def waiting(rule, chapter_id, deleted_at):
    """Asked to be deleted, and not done yet. Each new request has a new stamp."""
    stamp = rule.get("asked", {}).get(str(chapter_id), 0)
    return chapter_id in rule["removed"] and deleted_at != stamp


def check_rule(values):
    """A clean copy of what the page sends, or ValueError naming the field."""
    if not isinstance(values, dict):
        raise ValueError("rule")
    clean = {}
    for name in ("enabled", "new"):
        if type(values.get(name)) is not bool:
            raise ValueError(name)
        clean[name] = values[name]
    for name in ("from", "to"):
        value = values.get(name)
        if value is not None and (
            type(value) not in (int, float) or not 0 <= value < math.inf
        ):
            raise ValueError(name)
        clean[name] = value
    if None not in (clean["from"], clean["to"]) and clean["from"] > clean["to"]:
        raise ValueError("to")
    return clean


def read_rules(path):
    """Raises ValueError on a damaged file: taking it as empty would download everything."""
    try:
        with open(path) as file:
            rules = json.load(file)
    except FileNotFoundError:
        return {}
    if not isinstance(rules, dict):
        raise ValueError(path)
    for key, rule in rules.items():
        check_rule(rule)
        if not isinstance(rule.get("removed"), list) or "boundary" not in rule:
            raise ValueError(key)
    return rules


def write_rules(path, rules):
    with open(path + ".tmp", "w") as file:
        json.dump(rules, file)
        file.flush()
        os.fsync(file.fileno())
    os.replace(path + ".tmp", path)
