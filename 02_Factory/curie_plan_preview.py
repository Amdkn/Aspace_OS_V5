"""Render a caller-provided Curie plan projection, without fetching or writing it."""

import json
import re

_MAX_BYTES = 128 * 1024


def _require(condition):
    if not condition:
        raise ValueError("invalid Curie planning projection")


def _unique_pairs(pairs):
    result = {}
    for key, value in pairs:
        _require(key not in result)
        result[key] = value
    return result


def read_plan(stream):
    raw = stream.read(_MAX_BYTES + 1)
    _require(len(raw) <= _MAX_BYTES)
    data = json.loads(raw, object_pairs_hook=_unique_pairs)
    _require(isinstance(data, dict) and
             data.get("schema") == "aspace.lifeos.curie.plan-source-projection.v1" and
             data.get("read_only") is True)
    for counter in ("calendar_updates", "delegations", "quantitative_ipbd_cells_inferred"):
        _require(type(data.get(counter)) is int and data[counter] == 0)
    src = data.get("source")
    _require(isinstance(src, dict))
    _require(isinstance(src.get("url"), str) and
             re.fullmatch(r"https://docs\.google\.com/document/d/[A-Za-z0-9_-]+(/edit)?", src["url"]))
    for field in ("modified_time", "revision"):
        _require(isinstance(src.get(field), str) and 0 < len(src[field]) <= 512)
    cards = data.get("cards")
    _require(isinstance(cards, list) and 1 <= len(cards) <= 36)
    weeks = {}
    seen = set()
    for card in cards:
        _require(isinstance(card, dict) and card.get("status") == "PLAN_SOURCE_ONLY")
        key, week = card.get("key"), card.get("week")
        _require(isinstance(key, str) and isinstance(week, str) and
                 re.fullmatch(r"S(?:0[1-9]|1[0-2])", week) and
                 re.fullmatch(week + r"-O[1-3]", key) and key not in seen)
        seen.add(key)
        for field, cap in (("objective", 256), ("text", 8192)):
            _require(isinstance(card.get(field), str) and 0 < len(card[field].strip()) <= cap)
        cell = card.get("source")
        _require(isinstance(cell, dict) and
                 all(type(cell.get(k)) is int and 1 <= cell[k] <= 5000
                     for k in ("tableRow", "tableColumn")))
        weeks.setdefault(week, []).append({"key": key, "objective": card["objective"],
                                           "text": card["text"], "source": {
                                               "tableRow": cell["tableRow"],
                                               "tableColumn": cell["tableColumn"],
                                           }})
    return {
        "schema": "aspace.lifeos.curie.plan-preview.v1",
        "status": "PLAN_SOURCE_ONLY",
        "source": {k: src[k] for k in ("url", "revision", "modified_time")},
        "source_verified_by_preview": False,
        "quantitative_ipbd_cells_inferred": 0,
        "weeks": [{"week": week, "objectives": sorted(cards, key=lambda c: c["key"])}
                  for week, cards in sorted(weeks.items())],
    }
