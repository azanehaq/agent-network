"""Deterministic checks. No AI: recompute the totals and compare."""
import csv
import re
from collections import defaultdict

from . import config


def true_totals():
    with open(config.SALES_CSV, newline="", encoding="utf-8") as file:
        rows = list(csv.DictReader(file))
    by_region, by_product = defaultdict(int), defaultdict(int)
    for row in rows:
        revenue = int(row["units"]) * int(row["unit_price"])
        by_region[row["region"]] += revenue
        by_product[row["product"]] += revenue
    return {
        "orders": len(rows),
        "units": sum(int(row["units"]) for row in rows),
        "revenue": sum(by_region.values()),
        "by_region": dict(by_region),
        "by_product": dict(by_product),
    }


def facts(totals):
    """The labelled facts every report must state, one per line, as 'Label: value'."""
    lines = {
        "Total orders": totals["orders"],
        "Total units": totals["units"],
        "Total revenue": totals["revenue"],
    }
    lines |= {f"Revenue in {name}": value for name, value in sorted(totals["by_region"].items())}
    lines |= {f"Revenue from {name}": value for name, value in sorted(totals["by_product"].items())}
    lines["Top region"] = max(totals["by_region"], key=totals["by_region"].get)
    lines["Top product"] = max(totals["by_product"], key=totals["by_product"].get)
    return {label: str(value) for label, value in lines.items()}


def check_totals(result):
    expected = true_totals()
    if not isinstance(result, dict):
        return ["result is not a set of totals"]
    problems = [f"{key} should be {value}, got {result.get(key)}"
                for key, value in expected.items() if result.get(key) != value]
    return problems + [f"unexpected field '{key}'" for key in result if key not in expected]


def check_report(text):
    """Every fact must be present and right, and no other number may appear."""
    if not isinstance(text, str):
        return ["report is not text"]
    expected = facts(true_totals())
    plain = re.sub(r"(?<=\d),(?=\d)", "", text).replace("PKR", "").replace("*", "")
    stated = defaultdict(list)
    for line in plain.splitlines():
        label, colon, value = line.strip(" -\t").partition(":")
        if colon:
            stated[label.strip().lower()].append(value.strip(" ."))

    problems = []
    for label, value in expected.items():
        found = stated[label.lower()]
        if not found:
            problems.append(f"'{label}' is missing")
        elif any(item.lower() != value.lower() for item in found):
            problems.append(f"'{label}' should be {value}, got {', '.join(found)}")
    for number in re.findall(r"\d+(?:\.\d+)?", plain):
        if number not in expected.values():
            problems.append(f"unknown number {number}")
    return problems


def check_order_count(result):
    expected = {"orders": true_totals()["orders"]}
    return [] if result == expected else [f"should be {expected}, got {result}"]


CHECKS = {"count_orders": check_order_count, "compute_totals": check_totals, "write_report": check_report}
