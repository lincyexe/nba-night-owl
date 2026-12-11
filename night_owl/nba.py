"""Download NBA games from ESPN's public scoreboard into the local JSON files.

Source: https://site.api.espn.com (unofficial public API, no key, personal
use; it may change without notice). US broadcasters are ignored: "where to
watch" comes only from the hand-filled data/diffusion.json.

Anti-spoiler: nothing in this module ever prints or puts a score in an
error message.
"""

import http.client
import json
import os
import re
import tempfile
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

from night_owl.schedule import NEW_YORK, ScheduleError, load_games

ESPN_URL = "https://site.api.espn.com/apis/site/v2/sports/basketball/nba/scoreboard?dates={}"
USER_AGENT = "nba-night-owl"
TIMEOUT_SECONDS = 15
ESPN_HOST = "site.api.espn.com"
MAX_BYTES = 5 * 1024 * 1024  # a real day is a few hundred kB
SCORE_PATTERN = re.compile(r"[0-9]{1,3}")
ID_PATTERN = re.compile(r"[0-9]{1,20}")
# Statuses ESPN may mark "completed" although the game was not played.
NOT_PLAYED = {"STATUS_CANCELED", "STATUS_POSTPONED", "STATUS_FORFEIT", "STATUS_SUSPENDED"}


class NbaError(Exception):
    """Download or data problem, with a message for the user (no score in it)."""


class EspnOnlyRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Follow a redirect only if it stays on https://site.api.espn.com."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        target = urllib.parse.urlsplit(newurl)
        if target.scheme != "https" or target.hostname != ESPN_HOST:
            raise urllib.error.HTTPError(req.full_url, code, "redirection refusée", headers, fp)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


_ESPN_OPENER = urllib.request.build_opener(EspnOnlyRedirectHandler)


def fetch_day(us_date, opener=None):
    """Return ESPN's scoreboard payload for one US date."""
    if opener is None:
        opener = _ESPN_OPENER.open  # looked up at call time: redirects stay on ESPN
    url = ESPN_URL.format(f"{us_date:%Y%m%d}")
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    label = f"ESPN ({us_date:%d/%m/%Y})"
    try:
        with opener(request, timeout=TIMEOUT_SECONDS) as response:
            body = response.read(MAX_BYTES + 1)
    except urllib.error.HTTPError as error:
        raise NbaError(f"{label} : réponse HTTP {error.code}, réessaie plus tard.") from None
    except urllib.error.URLError:
        raise NbaError(f"{label} : impossible de joindre le serveur (pas de connexion ?).") from None
    except (OSError, http.client.HTTPException):
        raise NbaError(f"{label} : délai dépassé ou erreur réseau.") from None
    if len(body) > MAX_BYTES:
        raise NbaError(f"{label} : réponse trop volumineuse.")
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
    team = competitor.get("team")
    name = team.get("shortDisplayName") if isinstance(team, dict) else None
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
    try:
        local = start.astimezone(NEW_YORK)
        # The file stores a wall-clock time without offset: it must read back
        # to the same instant (not the case during the autumn repeated hour).
        reread = local.replace(tzinfo=None, fold=0).replace(tzinfo=NEW_YORK)
        same_instant = reread.astimezone(timezone.utc) == start.astimezone(timezone.utc)
    except (OverflowError, ValueError):
        raise _structure_error(event_id, "date") from None
    if not same_instant:  # second occurrence of the repeated autumn hour
        raise _structure_error(event_id, "heure ambiguë à New York")
    return local.strftime("%Y-%m-%dT%H:%M")


def parse_events(payload):
    """Turn one ESPN payload into (calendar entries, result entries)."""
    events = payload.get("events") if isinstance(payload, dict) else None
    if not isinstance(events, list):
        raise NbaError("ESPN : structure inattendue (liste \"events\" absente).")
    games, results = [], []
    for event in events:
        if not isinstance(event, dict) or not isinstance(event.get("id"), str):
            raise NbaError("ESPN : structure inattendue (match sans id).")
        if not ID_PATTERN.fullmatch(event["id"]):
            raise NbaError("ESPN : structure inattendue (id de match invalide).")  # never echo it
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
        if status_type.get("completed") is True and status_type.get("name") not in NOT_PLAYED:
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


def _write_temp_json(path, data):
    """Write data next to `path` in a hidden temporary file and return its path."""
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(data, handle, ensure_ascii=False, indent=2)
            handle.write("\n")
        os.chmod(tmp, 0o644)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise
    return Path(tmp)


def _replace_both(data_dir, calendar, results):
    """Replace calendrier.json and resultats.json together, or neither."""
    calendar_path = data_dir / "calendrier.json"
    results_path = data_dir / "resultats.json"
    temps = []
    try:
        temps.append(_write_temp_json(calendar_path, calendar))
        temps.append(_write_temp_json(results_path, results))
        try:
            load_games(temps[0])  # what maj writes must always load back
        except ScheduleError:
            raise NbaError("ESPN : données refusées par le calendrier, anciens fichiers conservés.") from None
        old_calendar = calendar_path.read_bytes() if calendar_path.exists() else None
        os.replace(temps[0], calendar_path)
        try:
            os.replace(temps[1], results_path)
        except OSError:
            _restore(calendar_path, old_calendar, data_dir)
            raise
    except OSError:
        raise NbaError(f"{data_dir} : écriture impossible, anciens fichiers conservés.") from None
    finally:
        for tmp in temps:
            tmp.unlink(missing_ok=True)


def _restore(calendar_path, old_calendar, data_dir):
    """Put the previous calendar back after the results could not be replaced."""
    restore = None
    try:
        if old_calendar is None:
            calendar_path.unlink(missing_ok=True)
        else:
            restore = _write_temp_bytes(calendar_path, old_calendar)
            os.replace(restore, calendar_path)
    except OSError:
        raise NbaError(f"{data_dir} : écriture interrompue, fichiers incohérents : relancer maj.") from None
    finally:
        if restore is not None:
            Path(restore).unlink(missing_ok=True)


def _write_temp_bytes(path, content):
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(content)
        os.chmod(tmp, 0o644)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise
    return tmp


def update(day, days, data_dir, opener=None):
    """Download US dates day-1 .. day+days-1 and replace the local files.

    Nothing is written unless every day was downloaded and parsed.
    """
    data_dir = Path(data_dir)
    broadcasts = load_broadcasts(data_dir / "diffusion.json")
    games, results = {}, {}
    try:
        us_dates = [day + timedelta(days=offset) for offset in range(-1, days)]
    except OverflowError:
        raise NbaError("dates hors limites pour maj.") from None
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

    try:
        data_dir.mkdir(parents=True, exist_ok=True)
    except OSError:
        raise NbaError(f"{data_dir} : écriture impossible, anciens fichiers conservés.") from None
    _replace_both(data_dir, calendar, list(results.values()))
    return {"journees": len(us_dates), "matchs": len(calendar), "resultats": len(results)}
