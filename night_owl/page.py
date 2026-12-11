"""The nights as a static local web page (no server, no JavaScript, no score).

The page is built only from the calendar and the settings: it never reads
resultats.json, so no score can end up in it. Every piece of data goes
through html.escape.
"""

import html
import os
import tempfile
from pathlib import Path

from night_owl.labels import SHORT_WEEKDAYS, long_date, short_start
from night_owl.sleep import LIVE_VERDICT, WEEKDAYS, verdict

DEFAULT_SETTINGS_NOTICE = "réglages par défaut utilisés"

STYLE = """
:root { color-scheme: light dark; --bg: #f6f7fb; --card: #ffffff; --text: #1d2130;
  --muted: #5d6478; --line: #dfe3ee; --live: #1f8a4c; --replay: #6b7280; --accent: #c2410c; }
@media (prefers-color-scheme: dark) {
  :root { --bg: #11131a; --card: #1b1e29; --text: #eceef5; --muted: #9aa1b5;
    --line: #2b3040; --live: #34c27a; --replay: #8a91a3; --accent: #fb923c; }
}
* { box-sizing: border-box; }
body { margin: 0; background: var(--bg); color: var(--text);
  font: 16px/1.45 system-ui, -apple-system, "Segoe UI", Roboto, sans-serif; }
main { max-width: 760px; margin: 0 auto; padding: 24px 16px 48px; }
header h1 { margin: 0 0 4px; font-size: 1.7rem; }
header h1 span { color: var(--accent); }
.meta { margin: 2px 0; color: var(--muted); font-size: 0.92rem; }
.warn { display: inline-block; margin: 8px 0 0; padding: 2px 10px; border-radius: 999px;
  border: 1px solid var(--accent); color: var(--accent); font-size: 0.85rem; }
section { margin-top: 28px; }
h2 { margin: 0 0 2px; font-size: 1.15rem; }
.count { margin: 0 0 10px; color: var(--muted); font-size: 0.9rem; }
ul { list-style: none; margin: 0; padding: 0; }
.game { display: grid; grid-template-columns: 9.5em 1fr auto; gap: 4px 12px; align-items: center;
  background: var(--card); border: 1px solid var(--line); border-radius: 12px;
  padding: 10px 14px; margin-bottom: 8px; }
.time { font-variant-numeric: tabular-nums; color: var(--muted); }
.teams { font-weight: 600; }
.tv { grid-column: 2; color: var(--muted); font-size: 0.9rem; }
.badge { grid-column: 3; grid-row: 1 / span 2; padding: 4px 12px; border-radius: 999px;
  color: #ffffff; font-size: 0.85rem; font-weight: 600; white-space: nowrap; }
.live .badge { background: var(--live); }
.replay .badge { background: var(--replay); }
.empty { color: var(--muted); font-style: italic; margin: 0; }
footer { margin-top: 36px; color: var(--muted); font-size: 0.85rem; }
@media (max-width: 520px) {
  .game { grid-template-columns: 1fr auto; }
  .time, .teams, .tv { grid-column: 1; }
  .badge { grid-column: 2; grid-row: 1 / span 3; }
}
"""


class PageError(Exception):
    """The page could not be written (message for the user)."""


def _e(value):
    return html.escape(str(value), quote=True)


def _hours(value):
    """7 -> "7", 7.0 -> "7", 12.75 -> "12,75" (French decimal comma)."""
    return f"{value:g}".replace(".", ",")


def _settings_lines(settings, used_defaults, updated_at):
    wake = ", ".join(
        f"{SHORT_WEEKDAYS[index]} {settings.wake_times[day]:%H:%M}" for index, day in enumerate(WEEKDAYS)
    )
    lines = [
        f'<p class="meta">Réveil : {_e(wake)}</p>',
        f'<p class="meta">Sommeil minimum : {_e(_hours(settings.min_sleep_hours))} h</p>',
    ]
    if updated_at is not None:
        lines.append(f'<p class="meta">Matchs mis à jour le {updated_at:%d/%m/%Y à %H:%M}</p>')
    if used_defaults:
        lines.append(f'<p class="warn">{_e(DEFAULT_SETTINGS_NOTICE)}</p>')
    return lines


def _night_section(day, games, settings):
    lines = ["<section>", f"<h2>Nuit du {_e(long_date(day))}</h2>"]
    if not games:
        lines.append('<p class="empty">Aucun match</p>')
        lines.append("</section>")
        return lines
    verdicts = [verdict(game, settings) for game in games]
    live = sum(v == LIVE_VERDICT for v in verdicts)
    lines.append(f'<p class="count">{live} en direct, {len(games) - live} replay</p>')
    lines.append("<ul>")
    for game, game_verdict in zip(games, verdicts):
        css = "live" if game_verdict == LIVE_VERDICT else "replay"
        lines.append(
            f'<li class="game {css}">'
            f'<span class="time">{_e(short_start(game.start_paris))}</span>'
            f'<span class="teams">{_e(game.away)} @ {_e(game.home)}</span>'
            f'<span class="tv">{_e(game.broadcaster_label)}</span>'
            f'<span class="badge">{_e(game_verdict)}</span>'
            "</li>"
        )
    lines.append("</ul>")
    lines.append("</section>")
    return lines


def render_document(intro, header_lines, body_lines, footer_lines, extra_style=""):
    """Return a full static page: shared head, style, title and footer frame.

    `intro` is plain text (escaped here); the *_lines are already escaped HTML.
    """
    lines = [
        "<!DOCTYPE html>",
        '<html lang="fr">',
        "<head>",
        '<meta charset="utf-8">',
        '<meta name="viewport" content="width=device-width, initial-scale=1">',
        "<title>NBA Night Owl</title>",
        f"<style>{STYLE}{extra_style}</style>",
        "</head>",
        "<body>",
        "<main>",
        "<header>",
        "<h1>NBA Night <span>Owl</span></h1>",
        f'<p class="meta">{_e(intro)}</p>',
        *header_lines,
        "</header>",
        *body_lines,
        "<footer>",
        *footer_lines,
        "</footer>",
        "</main>",
        "</body>",
        "</html>",
    ]
    return "\n".join(lines) + "\n"


def render_page(nights, settings, used_defaults, updated_at):
    """Return the HTML page for `nights`, a list of (date, games sorted by start)."""
    body = []
    for day, games in nights:
        body.extend(_night_section(day, games, settings))
    return render_document(
        "Les matchs des prochaines nuits, en heure de Paris, avec le verdict selon ton heure de réveil.",
        _settings_lines(settings, used_defaults, updated_at),
        body,
        [
            "<p>En direct : assez de sommeil avant ton réveil. Replay : à regarder le lendemain.</p>",
            "<p>Source des matchs : ESPN (API publique non officielle), via la commande maj. "
            "Page générée sur ton ordinateur, sans aucun score.</p>",
        ],
    )


def write_page(path, content):
    """Write a generated file (page or .ics) atomically; raise PageError on failure."""
    path = Path(path)
    tmp = None
    try:
        fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as handle:  # keep CRLF as is
            handle.write(content)
        os.chmod(tmp, 0o644)
        os.replace(tmp, path)
        tmp = None
    except (OSError, ValueError):
        raise PageError(f"{path} : écriture impossible.") from None
    finally:
        if tmp is not None:
            Path(tmp).unlink(missing_ok=True)
