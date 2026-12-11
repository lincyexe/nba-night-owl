"""Sleep rule and user settings for NBA Night Owl.

All calculations convert instants to UTC for elapsed-time arithmetic and back to
Europe/Paris via zoneinfo so daylight-saving transitions are always exact.
"""

import json
import math
import re
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path

from night_owl.schedule import PARIS, Game

WEEKDAYS = ("lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche")
DEFAULT_WAKE_TIMES = {
    "lundi": time(7, 30),
    "mardi": time(7, 30),
    "mercredi": time(7, 30),
    "jeudi": time(7, 30),
    "vendredi": time(7, 30),
    "samedi": time(9, 0),
    "dimanche": time(9, 0),
}
ESTIMATED_DURATION = timedelta(hours=2, minutes=30)
DEFAULT_MIN_SLEEP_HOURS = 7
MAX_SLEEP_HOURS = 24
LIVE_VERDICT = "en direct"
REPLAY_VERDICT = "replay"
TIME_PATTERN = re.compile(r"[0-9]{2}:[0-9]{2}")  # used with fullmatch: no "\n", ASCII digits only
SLEEP_HOURS_PATTERN = re.compile(r"[+-]?[0-9]+(?:\.[0-9]+)?")  # used with fullmatch


class SleepError(Exception):
    """Settings or sleep rule problem, with a message meant for the user (in French)."""


@dataclass(frozen=True)
class Settings:
    wake_times: dict[str, time]
    min_sleep_hours: int | float


def default_settings() -> Settings:
    """Return the default settings defined by the business rules."""
    return Settings(wake_times=dict(DEFAULT_WAKE_TIMES), min_sleep_hours=DEFAULT_MIN_SLEEP_HOURS)


def parse_weekday(text: str) -> str:
    """Validate a French weekday name (lundi .. dimanche)."""
    if text not in WEEKDAYS:
        raise SleepError(
            f'jour inconnu "{text}", attendu : lundi, mardi, mercredi, jeudi, vendredi, samedi ou dimanche.'
        )
    return text


def parse_wake_time(text: str) -> time:
    """Parse a strict HH:MM wake-up time."""
    error = SleepError(f'heure de réveil invalide "{text}", format attendu HH:MM.')
    if not isinstance(text, str) or not TIME_PATTERN.fullmatch(text):
        raise error
    hour, minute = int(text[:2]), int(text[3:])
    if not (0 <= hour <= 23 and 0 <= minute <= 59):
        raise error
    return time(hour, minute)


def parse_sleep_hours(text: str) -> int | float:
    """Parse a positive number of sleep hours up to 24."""
    error = SleepError(
        f'durée de sommeil invalide "{text}", attendu un nombre supérieur à 0 et au plus {MAX_SLEEP_HOURS} (ex. 7 ou 7.5).'
    )
    if not isinstance(text, str) or not SLEEP_HOURS_PATTERN.fullmatch(text):
        raise error
    value = float(text)
    if not math.isfinite(value) or not (0 < value <= MAX_SLEEP_HOURS):
        raise error
    return int(value) if value.is_integer() else value


def _parse_wake_times_dict(path: Path, raw_wake: object) -> dict[str, time]:
    if not isinstance(raw_wake, dict):
        raise SleepError(f'{path} : "reveil" doit être un objet JSON.')
    for day in raw_wake:
        if day not in WEEKDAYS:
            raise SleepError(f'{path} : jour inconnu "{day}" dans "reveil".')
    wake_times: dict[str, time] = {}
    for day in WEEKDAYS:
        if day not in raw_wake:
            raise SleepError(f'{path} : jour "{day}" manquant dans "reveil".')
        raw_time = raw_wake[day]
        if not isinstance(raw_time, str):
            raise SleepError(
                f'{path} : réveil du {day}, heure de réveil invalide "{raw_time}", format attendu HH:MM.'
            )
        try:
            wake_times[day] = parse_wake_time(raw_time)
        except SleepError as error:
            raise SleepError(f"{path} : réveil du {day}, {error}") from None
    return wake_times


def _parse_min_sleep_value(path: Path, value: object) -> int | float:
    if (
        isinstance(value, bool)
        or not isinstance(value, (int, float))
        # Bounds first: math.isfinite overflows on a huge integer, a comparison does not.
        or not (0 < value <= MAX_SLEEP_HOURS)
        or not math.isfinite(value)
    ):
        raise SleepError(
            f'{path} : "sommeil_min_heures" invalide ({value}), '
            f"attendu un nombre supérieur à 0 et au plus {MAX_SLEEP_HOURS}."
        )
    return value


def load_settings(path) -> tuple[Settings, bool]:
    """Load settings from `path`, or return `(default_settings(), True)` if absent."""
    path = Path(path)
    try:
        content = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return default_settings(), True
    except (OSError, UnicodeDecodeError) as error:
        raise SleepError(f"{path} : lecture impossible ({error}).") from None

    try:
        raw = json.loads(content)
    except json.JSONDecodeError as error:
        raise SleepError(f"{path} : JSON invalide (ligne {error.lineno}).") from None
    except RecursionError:
        raise SleepError(f"{path} : JSON invalide (structure trop imbriquée).") from None
    except ValueError:  # e.g. an integer over 4300 digits; after UnicodeDecodeError
        raise SleepError(f"{path} : JSON invalide (valeur illisible).") from None

    if not isinstance(raw, dict):
        raise SleepError(f"{path} : les réglages doivent être un objet JSON.")
    for key in ("reveil", "sommeil_min_heures"):
        if key not in raw:
            raise SleepError(f'{path} : clé "{key}" manquante.')

    wake_times = _parse_wake_times_dict(path, raw["reveil"])
    min_sleep = _parse_min_sleep_value(path, raw["sommeil_min_heures"])
    return Settings(wake_times=wake_times, min_sleep_hours=min_sleep), False


def save_settings(path, settings: Settings) -> None:
    """Write `settings` as formatted JSON to `path`."""
    path = Path(path)
    payload = {
        "reveil": {day: settings.wake_times[day].strftime("%H:%M") for day in WEEKDAYS},
        "sommeil_min_heures": settings.min_sleep_hours,
    }
    try:
        path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    except OSError as error:
        raise SleepError(f"{path} : écriture impossible ({error}).") from None


def estimated_end(start: datetime) -> datetime:
    """Return the estimated game end (start + 2h30 elapsed) in Paris time."""
    try:
        return (start.astimezone(timezone.utc) + ESTIMATED_DURATION).astimezone(PARIS)
    except OverflowError:
        raise SleepError("impossible de calculer la fin estimée du match (date hors limites).") from None


def applicable_wake_up(end: datetime, settings: Settings) -> datetime:
    """Return the first Paris instant strictly after `end` matching that weekday's wake-up time."""
    end_utc = end.astimezone(timezone.utc)
    base_day = end.astimezone(PARIS).date()
    for offset in range(15):
        if base_day > date.max - timedelta(days=offset):
            raise SleepError("impossible de calculer l'heure de réveil (date hors limites).")
        candidate_day = base_day + timedelta(days=offset)
        wake_time = settings.wake_times[WEEKDAYS[candidate_day.weekday()]]
        naive = datetime.combine(candidate_day, wake_time)
        for fold in (0, 1):
            candidate = naive.replace(tzinfo=PARIS, fold=fold)
            try:
                candidate_utc = candidate.astimezone(timezone.utc)
                round_trip = candidate_utc.astimezone(PARIS).replace(tzinfo=None)
            except OverflowError:
                raise SleepError("impossible de calculer l'heure de réveil (date hors limites).") from None
            if round_trip != naive:
                continue
            if candidate_utc > end_utc:
                return candidate_utc.astimezone(PARIS)
    raise SleepError("impossible de déterminer l'heure de réveil applicable.")


def verdict(game: Game, settings: Settings) -> str:
    """Return 'en direct' if (applicable wake-up - estimated end) >= min sleep, else 'replay'."""
    end = estimated_end(game.start)
    wake_up = applicable_wake_up(end, settings)
    sleep_duration = wake_up.astimezone(timezone.utc) - end.astimezone(timezone.utc)
    if sleep_duration >= timedelta(hours=settings.min_sleep_hours):
        return LIVE_VERDICT
    return REPLAY_VERDICT
