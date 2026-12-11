"""Command line: python3 -m night_owl <commande>.

User-facing errors go to stderr with exit code 1, never as a traceback.
"""

import argparse
import re
import sys
from datetime import date, datetime
from pathlib import Path

from night_owl.schedule import PARIS, ScheduleError, games_of_night, load_games

CALENDAR_PATH = Path("data") / "calendrier.json"
WEEKDAYS = ["lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche"]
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
DATE_PATTERN = re.compile(r"^\d{4}-\d{2}-\d{2}$")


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
    return parser


def parse_day(text):
    error = UsageError(f"date invalide \"{text}\", format attendu AAAA-MM-JJ.")
    if not DATE_PATTERN.match(text):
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


def format_night(games, day):
    if not games:
        return f"Aucun match la nuit du {long_date(day)}."
    lines = [f"Nuit du {long_date(day)} (heure de Paris)"]
    for game in games:
        start = game.start_paris
        lines.append(
            f"{SHORT_WEEKDAYS[start.weekday()]} {start:%d/%m %H:%M}  "
            f"{game.away} @ {game.home} - {game.broadcaster_label}"
        )
    return "\n".join(lines)


def run_tonight(args, now):
    day = parse_day(args.date) if args.date is not None else now.astimezone(PARIS).date()
    games = load_games(CALENDAR_PATH)
    print(format_night(games_of_night(games, day), day))
    return 0


def main(argv=None, now=None):
    """Run the CLI and return the exit code. `now` is injectable for tests."""
    now = now or datetime.now(PARIS)
    parser = build_parser()
    try:
        args = parser.parse_args(argv)
        if args.command == "ce-soir":
            return run_tonight(args, now)
        raise UsageError("commande manquante. Commandes : ce-soir.")
    except (UsageError, ScheduleError) as error:
        print(f"Erreur : {error}", file=sys.stderr)
        return 1
