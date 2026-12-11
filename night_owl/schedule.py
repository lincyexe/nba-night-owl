"""Load the NBA calendar and select the games of a night, in Paris time.

Calendar times are New York local times. Conversion always goes through
zoneinfo, never through a fixed offset: the US and Europe do not switch to
summer time on the same day.
"""

import json
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

NEW_YORK = ZoneInfo("America/New_York")
PARIS = ZoneInfo("Europe/Paris")
START_FORMAT = "%Y-%m-%dT%H:%M"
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
        raise ScheduleError(f"{path} : fichier introuvable.") from None
    except json.JSONDecodeError as error:
        raise ScheduleError(f"{path} : JSON invalide (ligne {error.lineno}).") from None
    except (OSError, UnicodeDecodeError) as error:
        raise ScheduleError(f"{path} : lecture impossible ({error}).") from None

    if not isinstance(raw, list):
        raise ScheduleError(f"{path} : le calendrier doit être une liste de matchs.")
    return [_parse_game(path, index, entry) for index, entry in enumerate(raw)]


def _parse_game(path, index, entry):
    label = f"match n°{index + 1}"
    if not isinstance(entry, dict):
        raise ScheduleError(f"{path} : {label} n'est pas un objet JSON.")
    if "id" in entry:
        label = f"match {entry['id']}"
    for key in REQUIRED_KEYS:
        if key not in entry:
            raise ScheduleError(f"{path} : {label}, clé \"{key}\" manquante.")
    try:
        start = datetime.strptime(str(entry["debut"]), START_FORMAT)
    except ValueError:
        raise ScheduleError(
            f"{path} : {label}, \"debut\" doit être au format AAAA-MM-JJTHH:MM "
            f"(heure de New York, sans fuseau), reçu \"{entry['debut']}\"."
        ) from None
    broadcaster = str(entry.get("diffusion") or "").strip() or None
    return Game(
        id=str(entry["id"]),
        start=start.replace(tzinfo=NEW_YORK),
        home=str(entry["domicile"]),
        away=str(entry["exterieur"]),
        broadcaster=broadcaster,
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
