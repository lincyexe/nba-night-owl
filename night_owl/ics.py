"""The "en direct" games of a night as an iCalendar file (RFC 5545).

Times are written in UTC (suffix Z), so no VTIMEZONE is needed. Each event
carries a display alarm 15 minutes before the start (the chief's correction
to the step 3 plan). Only the calendar is read: no score can get in.
"""

import unicodedata
from datetime import timezone

from night_owl.sleep import LIVE_VERDICT, estimated_end, verdict

UTC_FORMAT = "%Y%m%dT%H%M%SZ"
MAX_LINE_OCTETS = 75
REMINDER = "-PT15M"
UNSAFE_CATEGORIES = {"Cc", "Cs", "Zl", "Zp"}  # controls, lone surrogates, line/paragraph separators


def escape_text(value):
    """Escape a TEXT value: backslash, semicolon, comma and line breaks.

    Any other control character or Unicode line/paragraph separator (\\x85,
    \\u2028, \\x0b, \\x00...) becomes a space: RFC 5545 forbids them in TEXT and
    some readers would split the line there.
    """
    value = value.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,")
    value = value.replace("\r\n", "\\n").replace("\r", "\\n").replace("\n", "\\n")
    return "".join(" " if unicodedata.category(char) in UNSAFE_CATEGORIES else char for char in value)


def fold_line(line):
    """Fold a content line to at most 75 octets, never inside a UTF-8 character."""
    parts, current, size, limit = [], [], 0, MAX_LINE_OCTETS
    for char in line:
        width = len(char.encode("utf-8"))
        if size + width > limit:
            parts.append("".join(current))
            current, size, limit = [], 0, MAX_LINE_OCTETS - 1  # continuation lines start with a space
        current.append(char)
        size += width
    parts.append("".join(current))
    return "\r\n ".join(parts)


def _utc(moment):
    return moment.astimezone(timezone.utc).strftime(UTC_FORMAT)


def _event(game, now):
    summary = f"{game.away} @ {game.home}"
    return [
        "BEGIN:VEVENT",
        f"UID:{escape_text(game.id)}@night-owl",
        f"DTSTAMP:{_utc(now)}",
        f"DTSTART:{_utc(game.start)}",
        f"DTEND:{_utc(estimated_end(game.start))}",
        f"SUMMARY:{escape_text(summary)}",
        f"DESCRIPTION:{escape_text(f'Où regarder : {game.broadcaster_label}.')}",
        "BEGIN:VALARM",
        "ACTION:DISPLAY",
        f"DESCRIPTION:{escape_text(f'{summary} dans 15 minutes')}",
        f"TRIGGER:{REMINDER}",
        "END:VALARM",
        "END:VEVENT",
    ]


def live_games(games, settings):
    return [game for game in games if verdict(game, settings) == LIVE_VERDICT]


def render_calendar(games, now):
    """Return the .ics content (CRLF line endings) for already selected games."""
    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//NBA Night Owl//FR",
        "CALSCALE:GREGORIAN",
        "METHOD:PUBLISH",
    ]
    for game in games:
        lines.extend(_event(game, now))
    lines.append("END:VCALENDAR")
    return "".join(fold_line(line) + "\r\n" for line in lines)
