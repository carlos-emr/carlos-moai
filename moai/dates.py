# SPDX-FileCopyrightText: Copyright (c) 2026 CARLOS Contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""Calendar-only dates from explicit service labels. Never guess the day/month order."""

import re
from datetime import date

LABEL = re.compile(
    r"(?i)\b(?:observation date|date of service|study date|date du service|date de l['’]examen)\b[ \t.:]*"
)
CALENDAR = re.compile(r"(\d{4})([-./])(\d{2})\2(\d{2})\b")


def normalized(value):
    found = CALENDAR.fullmatch(value or "")
    if found:
        try:
            return date(int(found[1]), int(found[3]), int(found[4])).isoformat()
        except ValueError:
            pass
    return ""


def services(text):
    values = []
    for label in LABEL.finditer(text):
        match = CALENDAR.match(text, label.end())
        values.append(normalized(match[0]) if match else "")
    return values


def observation(bodies):
    """Multiple labels must agree. An illegible value cannot be silently ignored."""
    readings = {}
    for number, text in enumerate(bodies, 1):
        for value in services(text):
            readings.setdefault(value, number)
    if len(readings) != 1 or "" in readings:
        return "", None
    return next(iter(readings.items()))
