"""Load the NBA calendar and select the games of a night, in Paris time.

Calendar times are New York local times. Conversion always goes through
zoneinfo, never through a fixed offset: the US and Europe do not switch to
summer time on the same day.
"""

import json
import re
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

NEW_YORK = ZoneInfo("America/New_York")
PARIS = ZoneInfo("Europe/Paris")
START_FORMAT = "%Y-%m-%dT%H:%M"
START_PATTERN = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}")  # fullmatch, ASCII digits
REQUIRED_KEYS = ("id", "debut", "domicile", "exterieur")
UNKNOWN_BROADCASTER = "diffuseur inconnu"
NIGHT_START = time(18, 0)
NIGHT_END = time(12, 0)


class ScheduleError(Exception):
    """Calendar problem, with a message meant for the user (in French)."""


@dataclass(frozen=True)
class Game:
    id: str
    start: datetime  # aware, America/New_York
    home: str
    away: str
    broadcaster: str | None

    @property
    def start_paris(self):
        return self.start.astimezone(PARIS)

    @property
    def broadcaster_label(self):
        return self.broadcaster or UNKNOWN_BROADCASTER


def load_games(path):
    """Read the calendar file and return its games, or raise ScheduleError."""
    path = Path(path)
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise ScheduleError(
            f"{path} : fichier introuvable. Lancer \"python3 -m night_owl maj\" pour télécharger "
            "les matchs, ou copier data/exemple/calendrier.json."
        ) from None
    except json.JSONDecodeError as error:
        raise ScheduleError(f"{path} : JSON invalide (ligne {error.lineno}).") from None
    except RecursionError:
        raise ScheduleError(f"{path} : JSON invalide (structure trop imbriquée).") from None
    except (OSError, UnicodeDecodeError) as error:
        raise ScheduleError(f"{path} : lecture impossible ({error}).") from None
    except ValueError:  # e.g. an integer over 4300 digits; after UnicodeDecodeError
        raise ScheduleError(f"{path} : JSON invalide (valeur illisible).") from None

    if not isinstance(raw, list):
        raise ScheduleError(f"{path} : le calendrier doit être une liste de matchs.")
    games = []
    seen = set()
    for index, entry in enumerate(raw):
        game = _parse_game(path, index, entry)
        if game.id in seen:
            raise ScheduleError(f"{path} : id \"{game.id}\" en double, chaque match doit avoir un id unique.")
        seen.add(game.id)
        games.append(game)
    return games


def _encodable(value):
    """False for text that cannot be written as UTF-8 (lone surrogates such as \\ud800)."""
    try:
        value.encode("utf-8")
    except UnicodeEncodeError:
        return False
    return True


def _check_encodable(path, label, key, value):
    if not _encodable(value):  # never echo the value: printing it would crash
        raise ScheduleError(f"{path} : {label}, \"{key}\" contient un caractère invalide.")


def _text(path, label, entry, key):
    value = entry[key]
    if not isinstance(value, str) or not value.strip():
        raise ScheduleError(f"{path} : {label}, \"{key}\" doit être un texte non vide.")
    _check_encodable(path, label, key, value)
    return value.strip()


def _parse_start(path, label, value):
    error = ScheduleError(
        f"{path} : {label}, \"debut\" doit être au format AAAA-MM-JJTHH:MM "
        f"(heure de New York, sans fuseau), reçu \"{value}\"."
    )
    if not isinstance(value, str) or not START_PATTERN.fullmatch(value):
        raise error
    try:
        naive = datetime.strptime(value, START_FORMAT)
    except ValueError:
        raise error from None
    start = naive.replace(tzinfo=NEW_YORK)
    # A time skipped by the spring change does not survive a round trip via UTC.
    # An ambiguous autumn time (01:30 twice) keeps its first occurrence (fold=0).
    try:
        round_trip = start.astimezone(timezone.utc).astimezone(NEW_YORK).replace(tzinfo=None)
        start.astimezone(PARIS)  # must also be representable once displayed in Paris
    except OverflowError:
        raise error from None
    if round_trip != naive:
        raise ScheduleError(
            f"{path} : {label}, \"debut\" {value} n'existe pas à New York (changement d'heure)."
        )
    return start


def _parse_broadcaster(path, label, entry):
    value = entry.get("diffusion")
    if value is None:
        return None
    if not isinstance(value, str):
        raise ScheduleError(f"{path} : {label}, \"diffusion\" doit être un texte ou null.")
    _check_encodable(path, label, "diffusion", value)
    return value.strip() or None


def _parse_game(path, index, entry):
    label = f"match n°{index + 1}"
    if not isinstance(entry, dict):
        raise ScheduleError(f"{path} : {label} n'est pas un objet JSON.")
    for key in REQUIRED_KEYS:
        if key not in entry:
            if isinstance(entry.get("id"), str) and entry["id"].strip() and _encodable(entry["id"]):
                label = f"match {entry['id'].strip()}"
            raise ScheduleError(f"{path} : {label}, clé \"{key}\" manquante.")
    game_id = _text(path, label, entry, "id")
    label = f"match {game_id}"
    return Game(
        id=game_id,
        start=_parse_start(path, label, entry["debut"]),
        home=_text(path, label, entry, "domicile"),
        away=_text(path, label, entry, "exterieur"),
        broadcaster=_parse_broadcaster(path, label, entry),
    )


def night_window(day):
    """The night of `day`: from day 18:00 (inclusive) to day+1 12:00 (exclusive), Paris."""
    start = datetime.combine(day, NIGHT_START, tzinfo=PARIS)
    end = datetime.combine(day + timedelta(days=1), NIGHT_END, tzinfo=PARIS)
    return start, end


def games_of_night(games, day: date):
    """Games starting during the night of `day`, sorted by start time."""
    start, end = night_window(day)
    return sorted((g for g in games if start <= g.start_paris < end), key=lambda g: g.start)
