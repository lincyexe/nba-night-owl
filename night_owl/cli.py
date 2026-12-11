"""Command line: python3 -m night_owl <commande>.

User-facing errors go to stderr with exit code 1, never as a traceback.
"""

import argparse
import re
import sys
from datetime import date, datetime
from pathlib import Path

from night_owl.schedule import PARIS, ScheduleError, games_of_night, load_games
from night_owl.sleep import (
    WEEKDAYS,
    Settings,
    SleepError,
    default_settings,
    load_settings,
    parse_sleep_hours,
    parse_wake_time,
    parse_weekday,
    save_settings,
    verdict,
)

CALENDAR_PATH = Path("data") / "calendrier.json"
SETTINGS_PATH = Path("reglages.json")
SHORT_WEEKDAYS = ["lun.", "mar.", "mer.", "jeu.", "ven.", "sam.", "dim."]


class UsageError(Exception):
    """Bad command line, reported like any other user error."""


ARGPARSE_MESSAGES = [
    ("unrecognized arguments:", "arguments inconnus :"),
    ("invalid choice:", "choix invalide :"),
    ("the following arguments are required:", "arguments obligatoires manquants :"),
    ("expected one argument", "une valeur est attendue"),
    ("(choose from", "(choix possibles :"),
]
DATE_PATTERN = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")  # fullmatch, ASCII digits


class Parser(argparse.ArgumentParser):
    def error(self, message):
        for english, french in ARGPARSE_MESSAGES:
            message = message.replace(english, french)
        raise UsageError(message)


def build_parser():
    parser = Parser(prog="python3 -m night_owl", description="NBA Night Owl")
    commands = parser.add_subparsers(dest="command", metavar="<commande>")
    tonight = commands.add_parser("ce-soir", help="les matchs de la nuit en heure de Paris")
    tonight.add_argument("--date", help="nuit du AAAA-MM-JJ (défaut : aujourd'hui à Paris)")
    wake = commands.add_parser("reveil", help="régler l'heure de réveil d'un jour de la semaine")
    wake.add_argument("jour", help="jour de la semaine (lundi ... dimanche)")
    wake.add_argument("heure", help="heure de réveil au format HH:MM")
    sleep_cmd = commands.add_parser("sommeil", help="régler le sommeil minimum en heures")
    sleep_cmd.add_argument("heures", help="durée minimum de sommeil en heures (ex. 7 ou 7.5)")
    return parser


def parse_day(text):
    error = UsageError(f"date invalide \"{text}\", format attendu AAAA-MM-JJ.")
    if not DATE_PATTERN.fullmatch(text):
        raise error
    try:
        day = date.fromisoformat(text)
    except ValueError:
        raise error from None
    if day == date.max:  # the night ends the next day, which does not exist
        raise error
    return day


def long_date(day):
    return f"{WEEKDAYS[day.weekday()]} {day:%d/%m/%Y}"


def format_night(games, day, settings=None):
    if not games:
        return f"Aucun match la nuit du {long_date(day)}."
    if settings is None:
        settings = default_settings()
    lines = [f"Nuit du {long_date(day)} (heure de Paris)"]
    for game in games:
        start = game.start_paris
        game_verdict = verdict(game, settings)
        lines.append(
            f"{SHORT_WEEKDAYS[start.weekday()]} {start:%d/%m %H:%M}  "
            f"{game.away} @ {game.home} - {game.broadcaster_label} - {game_verdict}"
        )
    return "\n".join(lines)


def run_tonight(args, now):
    day = parse_day(args.date) if args.date is not None else now.astimezone(PARIS).date()
    games = load_games(CALENDAR_PATH)
    settings, used_defaults = load_settings(SETTINGS_PATH)
    if used_defaults:
        print("réglages par défaut utilisés", file=sys.stderr)
    print(format_night(games_of_night(games, day), day, settings))
    return 0


def run_wake(args):
    day = parse_weekday(args.jour)
    wake_time = parse_wake_time(args.heure)
    settings, _ = load_settings(SETTINGS_PATH)
    updated_wake_times = dict(settings.wake_times)
    updated_wake_times[day] = wake_time
    save_settings(
        SETTINGS_PATH,
        Settings(wake_times=updated_wake_times, min_sleep_hours=settings.min_sleep_hours),
    )
    print(f"Réveil du {day} réglé sur {wake_time:%H:%M}.")
    return 0


def run_sleep(args):
    hours = parse_sleep_hours(args.heures)
    settings, _ = load_settings(SETTINGS_PATH)
    save_settings(
        SETTINGS_PATH,
        Settings(wake_times=dict(settings.wake_times), min_sleep_hours=hours),
    )
    print(f"Sommeil minimum réglé sur {hours} h.")
    return 0


def main(argv=None, now=None):
    """Run the CLI and return the exit code. `now` is injectable for tests."""
    now = now or datetime.now(PARIS)
    parser = build_parser()
    try:
        args = parser.parse_args(argv)
        if args.command == "ce-soir":
            return run_tonight(args, now)
        if args.command == "reveil":
            return run_wake(args)
        if args.command == "sommeil":
            return run_sleep(args)
        raise UsageError("commande manquante. Commandes : ce-soir, reveil, sommeil.")
    except (UsageError, ScheduleError, SleepError) as error:
        print(f"Erreur : {error}", file=sys.stderr)
        return 1
