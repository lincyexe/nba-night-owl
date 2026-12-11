"""Download NBA games from ESPN's public scoreboard into the local JSON files.

Source: https://site.api.espn.com (unofficial public API, no key, personal
use; it may change without notice). US broadcasters are ignored: "where to
watch" comes only from the hand-filled data/diffusion.json.

Anti-spoiler: nothing in this module ever prints or puts a score in an
error message.
"""

import json
import os
import re
import tempfile
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

from night_owl.schedule import NEW_YORK

ESPN_URL = "https://site.api.espn.com/apis/site/v2/sports/basketball/nba/scoreboard?dates={}"
USER_AGENT = "nba-night-owl"
TIMEOUT_SECONDS = 15
SCORE_PATTERN = re.compile(r"[0-9]{1,3}")


class NbaError(Exception):
    """Download or data problem, with a message for the user (no score in it)."""


def fetch_day(us_date, opener=urllib.request.urlopen):
    """Return ESPN's scoreboard payload for one US date."""
    url = ESPN_URL.format(f"{us_date:%Y%m%d}")
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    label = f"ESPN ({us_date:%d/%m/%Y})"
    try:
        with opener(request, timeout=TIMEOUT_SECONDS) as response:
            body = response.read()
    except urllib.error.HTTPError as error:
        raise NbaError(f"{label} : réponse HTTP {error.code}, réessaie plus tard.") from None
    except urllib.error.URLError:
        raise NbaError(f"{label} : impossible de joindre le serveur (pas de connexion ?).") from None
    except (TimeoutError, OSError):
        raise NbaError(f"{label} : délai dépassé ou erreur réseau.") from None
    try:
        return json.loads(body)
    except (ValueError, RecursionError):
        raise NbaError(f"{label} : réponse illisible (JSON invalide).") from None


def _structure_error(event_id, what):
    return NbaError(f"ESPN : structure inattendue pour le match espn-{event_id} ({what}).")


def _team(event_id, competitors, side):
    matches = [c for c in competitors if isinstance(c, dict) and c.get("homeAway") == side]
    if len(matches) != 1:
        raise _structure_error(event_id, f"équipe {side}")
    competitor = matches[0]
    name = (competitor.get("team") or {}).get("shortDisplayName")
    if not isinstance(name, str) or not name.strip():
        raise _structure_error(event_id, f"nom de l'équipe {side}")
    return name.strip(), competitor


def _score(event_id, competitor):
    value = competitor.get("score")
    if not isinstance(value, str) or not SCORE_PATTERN.fullmatch(value):
        raise _structure_error(event_id, "score illisible")  # never echo the value
    return int(value)


def _new_york_start(event_id, value):
    try:
        start = datetime.fromisoformat(value)
    except (TypeError, ValueError):
        raise _structure_error(event_id, "date") from None
    if start.tzinfo is None:
        raise _structure_error(event_id, "date sans fuseau")
    return start.astimezone(NEW_YORK).strftime("%Y-%m-%dT%H:%M")


def parse_events(payload):
    """Turn one ESPN payload into (calendar entries, result entries)."""
    events = payload.get("events") if isinstance(payload, dict) else None
    if not isinstance(events, list):
        raise NbaError("ESPN : structure inattendue (liste \"events\" absente).")
    games, results = [], []
    for event in events:
        if not isinstance(event, dict) or not isinstance(event.get("id"), str):
            raise NbaError("ESPN : structure inattendue (match sans id).")
        event_id = event["id"]
        if "date" not in event:
            raise _structure_error(event_id, "date")
        competitions = event.get("competitions")
        if not isinstance(competitions, list) or not competitions or not isinstance(competitions[0], dict):
            raise _structure_error(event_id, "competitions")
        competitors = competitions[0].get("competitors")
        if not isinstance(competitors, list):
            raise _structure_error(event_id, "competitors")
        home, home_entry = _team(event_id, competitors, "home")
        away, away_entry = _team(event_id, competitors, "away")
        game_id = f"espn-{event_id}"
        games.append({
            "id": game_id,
            "debut": _new_york_start(event_id, event["date"]),
            "domicile": home,
            "exterieur": away,
        })
        status = event.get("status") if isinstance(event.get("status"), dict) else {}
        status_type = status.get("type") if isinstance(status.get("type"), dict) else {}
        if status_type.get("completed") is True:
            period = status.get("period")
            if not isinstance(period, int) or isinstance(period, bool):
                raise _structure_error(event_id, "période")
            results.append({
                "id": game_id,
                "points_domicile": _score(event_id, home_entry),
                "points_exterieur": _score(event_id, away_entry),
                "prolongation": period > 4,
            })
    return games, results


def load_broadcasts(path):
    """Read the hand-filled French broadcasters file; absent means empty."""
    path = Path(path)
    empty = {"equipes": {}, "matchs": {}}
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return empty
    except (OSError, ValueError, RecursionError):
        raise NbaError(f"{path} : JSON invalide ou illisible.") from None
    if not isinstance(raw, dict):
        raise NbaError(f"{path} : doit être un objet avec \"equipes\" et \"matchs\".")
    broadcasts = {}
    for key in ("equipes", "matchs"):
        table = raw.get(key, {})
        if not isinstance(table, dict) or not all(
            isinstance(k, str) and isinstance(v, str) for k, v in table.items()
        ):
            raise NbaError(f"{path} : \"{key}\" doit associer des textes à des textes.")
        broadcasts[key] = {k: v.strip() for k, v in table.items() if v.strip()}
    return broadcasts


def _broadcaster(game, broadcasts):
    return (
        broadcasts["matchs"].get(game["id"])
        or broadcasts["equipes"].get(game["domicile"])
        or broadcasts["equipes"].get(game["exterieur"])
    )


def _write_json_atomic(path, data):
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(data, handle, ensure_ascii=False, indent=2)
            handle.write("\n")
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def update(day, days, data_dir, opener=urllib.request.urlopen):
    """Download US dates day-1 .. day+days-1 and replace the local files.

    Nothing is written unless every day was downloaded and parsed.
    """
    data_dir = Path(data_dir)
    broadcasts = load_broadcasts(data_dir / "diffusion.json")
    games, results = {}, {}
    us_dates = [day + timedelta(days=offset) for offset in range(-1, days)]
    for us_date in us_dates:
        day_games, day_results = parse_events(fetch_day(us_date, opener))
        games.update((g["id"], g) for g in day_games)
        results.update((r["id"], r) for r in day_results)

    calendar = []
    for game in sorted(games.values(), key=lambda g: (g["debut"], g["id"])):
        broadcaster = _broadcaster(game, broadcasts)
        if broadcaster:
            game = {**game, "diffusion": broadcaster}
        calendar.append(game)

    data_dir.mkdir(parents=True, exist_ok=True)
    _write_json_atomic(data_dir / "calendrier.json", calendar)
    _write_json_atomic(data_dir / "resultats.json", list(results.values()))
    return {"journees": len(us_dates), "matchs": len(calendar), "resultats": len(results)}
