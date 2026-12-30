"""Plain-wording rewrites and safety checks applied before planning."""
from __future__ import annotations

import re

ID_NAME = re.compile(r"(?:^|[_ ])(?:[Ii][Dd]|[Nn]o|[Nn]umber|[Cc]ode)$|(?<=[a-z])(?:ID|Id|No|Number|Code)$|^(?:ID|id)$")
QUANTITY_NAMES = ("quantity", "qty", "units")


def is_identifier(column: str) -> bool:
    return bool(ID_NAME.search(column))


def rephrase(question: str, columns: list[str], numeric: list[str]) -> str:
    """Rewrite everyday wording into words the planner understands."""
    text = f" {question} "

    def swap(pattern: str, replacement: str) -> None:
        nonlocal text
        text = re.sub(pattern, replacement, text, flags=re.I)

    swap(r"\b(add|sum) up( all)?( of)?( the)?\b", "total")
    swap(r"\bin total\b|\bplease\b", "")
    swap(r"\boverall\b", "total")
    swap(r"\b(typical|usual)\b", "median")
    swap(r"\bbiggest\b|\blargest\b", "highest")
    swap(r"\bsmallest\b|\bfewest\b", "lowest")
    swap(r"\bper (item|unit)\b", "")
    quantity = next((c for c in numeric if c.lower() in QUANTITY_NAMES), None)
    if quantity:
        swap(r"\bhow many (units|items)\b", f"total {quantity}")
        swap(r"\b(units|items)\b", quantity)
        swap(rf"^\s*{quantity} by\b", f" total {quantity} by")
    prices = [c for c in numeric if "price" in c.lower()]
    if len(prices) == 1:
        swap(r"(?<![\w])price\b", prices[0])
    if not re.search(r"\b(which|by|per|each|every|across|top|bottom)\b", text, re.I):
        swap(r"\bhighest\b", "maximum")
        swap(r"\blowest\b", "minimum")
    return re.sub(r"\s+", " ", text).strip()


def unknown_group(question: str, columns: list[str], known_metrics: set[str]) -> str | None:
    """Return the word after 'by' or 'per' when no column matches it."""
    skip = r"(?:(?:the|a|an|all|each|every|total|average|mean|median|maximum|minimum|highest|lowest|sum of)\s+)*"
    names = [re.sub(r"[_ ]", "", c.lower()) for c in columns]
    for match in re.finditer(rf"\b(?:by|per|for each|for every|across)\s+{skip}([A-Za-z_]+)", question, re.I):
        word = match.group(1).lower()
        stem = word[:-3] + "y" if word.endswith("ies") else word.rstrip("s")
        if stem and not any(stem in name for name in names) and word not in known_metrics and stem not in known_metrics:
            return word
    return None


def measured_identifier(question: str, columns: list[str]) -> str | None:
    """Return an ID column that the question tries to calculate with (grouping by it is fine)."""
    for column in filter(is_identifier, columns):
        parts = re.findall(r"[A-Z]+(?![a-z])|[A-Z]?[a-z]+|\d+", column)
        name = r"[_ ]?".join(map(re.escape, parts))
        for match in re.finditer(rf"(?<![A-Za-z]){name}(?![A-Za-z])", question, re.I):
            if not re.search(r"\b(by|per|each|every|across)\s+$", question[:match.start()], re.I):
                return column
    return None
