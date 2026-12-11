"""Command line: python3 -m night_owl <commande>.

User-facing errors go to stderr with exit code 1, never as a traceback.
"""

import argparse
import re
import sys
import unicodedata
import webbrowser
from datetime import date, datetime, timedelta
from pathlib import Path

from night_owl.brief import DULL, POSTPONED, TIGHT, ResultsError, group_games, load_results, render_brief
from night_owl.ics import live_games, render_calendar
from night_owl.labels import long_date, short_start
from night_owl.nba import NbaError, update
from night_owl.page import PageError, render_page, write_page
from night_owl.schedule import PARIS, ScheduleError, games_of_night, load_games
from night_owl.sleep import (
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

DATA_DIR = Path("data")
CALENDAR_PATH = DATA_DIR / "calendrier.json"
RESULTS_PATH = DATA_DIR / "resultats.json"
DEFAULT_BRIEF = "brief.html"
DEFAULT_DAYS = 7
MAX_DAYS = 31
DAYS_PATTERN = re.compile(r"[0-9]{1,2}")  # fullmatch, ASCII digits
SETTINGS_PATH = Path("reglages.json")
DEFAULT_PAGE = "night-owl.html"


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
    tonight.add_argument("--ics", help="exporter les matchs en direct dans ce fichier agenda (.ics)")
    wake = commands.add_parser("reveil", help="régler l'heure de réveil d'un jour de la semaine")
    wake.add_argument("jour", help="jour de la semaine (lundi ... dimanche)")
    wake.add_argument("heure", help="heure de réveil au format HH:MM")
    sleep_cmd = commands.add_parser("sommeil", help="régler le sommeil minimum en heures")
    sleep_cmd.add_argument("heures", help="durée minimum de sommeil en heures (ex. 7 ou 7.5)")
    refresh = commands.add_parser("maj", help="télécharger les matchs NBA (source : ESPN)")
    refresh.add_argument("--date", help="à partir du AAAA-MM-JJ (défaut : aujourd'hui à Paris)")
    refresh.add_argument("--jours", default=str(DEFAULT_DAYS),
                         help=f"nombre de jours à partir de la date (défaut : {DEFAULT_DAYS}, max {MAX_DAYS})")
    morning = commands.add_parser("brief", help="le brief du matin sans aucun score")
    morning.add_argument("--date", help="date du réveil AAAA-MM-JJ, classe la nuit de la veille "
                                        "(défaut : aujourd'hui à Paris)")
    morning.add_argument("--out", default=DEFAULT_BRIEF, help=f"fichier HTML (défaut : {DEFAULT_BRIEF})")
    web = commands.add_parser("page", help="les prochaines nuits sur une page web locale")
    web.add_argument("--date", help="à partir de la nuit du AAAA-MM-JJ (défaut : aujourd'hui à Paris)")
    web.add_argument("--jours", default=str(DEFAULT_DAYS),
                     help=f"nombre de nuits (défaut : {DEFAULT_DAYS}, max {MAX_DAYS})")
    web.add_argument("--out", default=DEFAULT_PAGE, help=f"fichier HTML (défaut : {DEFAULT_PAGE})")
    web.add_argument("--sans-ouvrir", action="store_true", help="ne pas ouvrir le navigateur")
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
            f"{short_start(start)}  "
            f"{game.away} @ {game.home} - {game.broadcaster_label} - {game_verdict}"
        )
    return "\n".join(lines)


def _printable_name(text):
    """False for a name that cannot be printed safely: not UTF-8, control or format characters.

    Format characters (Cf) include U+202E, which would print the name backwards.
    """
    try:
        text.encode("utf-8")
    except UnicodeEncodeError:
        return False
    return all(unicodedata.category(char) not in ("Cc", "Cf", "Zl", "Zp") for char in text)


def _output_path(text, suffix, kind):
    """Only a real `<name><suffix>` file: never overwrite the calendar or the settings."""
    if not _printable_name(text):  # never echo it: printing it could crash or garble the terminal
        raise UsageError(f"{kind} invalide : nom illisible.")
    if not text.endswith(suffix) or Path(text).name == suffix:
        raise UsageError(f"{kind} invalide \"{text}\", il doit finir par {suffix}.")
    return Path(text)


def parse_ics_path(text):
    """The `--ics` file: a printable name ending with .ics."""
    return _output_path(text, ".ics", "fichier agenda")


def run_tonight(args, now):
    ics_path = parse_ics_path(args.ics) if args.ics is not None else None
    day = parse_day(args.date) if args.date is not None else now.astimezone(PARIS).date()
    games = load_games(CALENDAR_PATH)
    settings, used_defaults = load_settings(SETTINGS_PATH)
    if used_defaults:
        print("réglages par défaut utilisés", file=sys.stderr)
    night = games_of_night(games, day)
    if ics_path is not None:
        live = live_games(night, settings)
        write_page(ics_path, render_calendar(live, now))  # written before any output
    print(format_night(night, day, settings))
    if ics_path is not None:
        plural = "s" if len(live) > 1 else ""
        print(f"Agenda écrit : {args.ics} ({len(live)} match{plural} en direct).")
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


def parse_days(text):
    if not DAYS_PATTERN.fullmatch(text) or not (1 <= int(text) <= MAX_DAYS):
        raise UsageError(f"nombre de jours invalide \"{text}\", attendu un entier de 1 à {MAX_DAYS}.")
    return int(text)


def run_refresh(args, now, opener):
    day = parse_day(args.date) if args.date is not None else now.astimezone(PARIS).date()
    days = parse_days(args.jours)
    kwargs = {"opener": opener} if opener is not None else {}
    summary = update(day, days, DATA_DIR, **kwargs)
    # Anti-spoiler: counts only, never a score.
    print(
        f"{summary['journees']} journées récupérées : {summary['matchs']} matchs, "
        f"{summary['resultats']} résultats enregistrés (scores cachés)."
    )
    return 0


def parse_page_path(text):
    """The `--out` file of page and brief: a printable name ending with .html."""
    return _output_path(text, ".html", "fichier de sortie")


def _update_time(path):
    """Last `maj` (modification time of a data file) in Paris, or None if unreadable."""
    try:
        return datetime.fromtimestamp(path.stat().st_mtime, PARIS)
    except (OSError, OverflowError, ValueError):
        return None


def run_page(args, now, browser_open):
    out = parse_page_path(args.out)
    day = parse_day(args.date) if args.date is not None else now.astimezone(PARIS).date()
    days = parse_days(args.jours)
    try:
        day + timedelta(days=days)  # the last night ends the next day
    except OverflowError:
        raise UsageError("dates hors limites pour page.") from None
    nights_days = [day + timedelta(days=offset) for offset in range(days)]
    games = load_games(CALENDAR_PATH)
    updated_at = _update_time(CALENDAR_PATH)
    settings, used_defaults = load_settings(SETTINGS_PATH)
    if used_defaults:
        print("réglages par défaut utilisés", file=sys.stderr)
    nights = [(night, games_of_night(games, night)) for night in nights_days]
    write_page(out, render_page(nights, settings, used_defaults, updated_at))
    print(f"Page écrite : {args.out}")
    if not args.sans_ouvrir:
        try:
            opened = browser_open(out.resolve().as_uri())
        except (webbrowser.Error, OSError, RuntimeError):
            opened = False
        if not opened:
            print("Ouvre-la dans ton navigateur (navigateur introuvable).")
    return 0


def _count(number, word):
    return f"{number} {word}{'s' if number > 1 else ''}"


def run_brief(args, now):
    out = parse_page_path(args.out)
    wake_day = parse_day(args.date) if args.date is not None else now.astimezone(PARIS).date()
    try:
        night = wake_day - timedelta(days=1)
    except OverflowError:
        raise UsageError("dates hors limites pour brief.") from None
    games = load_games(CALENDAR_PATH)
    results = load_results(RESULTS_PATH, {game.id for game in games})
    groups = group_games(games_of_night(games, night), results)
    write_page(out, render_brief(night, groups, _update_time(RESULTS_PATH)))
    # Counts only: never a score.
    print(
        f"Brief écrit : {args.out} ({_count(len(groups[TIGHT]), 'serré')}, "
        f"{len(groups[DULL])} sans suspense, {_count(len(groups[POSTPONED]), 'reporté')})."
    )
    return 0


def main(argv=None, now=None, opener=None, browser_open=None):
    """Run the CLI and return the exit code. `now` and the I/O are injectable for tests."""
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
        if args.command == "maj":
            return run_refresh(args, now, opener)
        if args.command == "page":
            return run_page(args, now, browser_open or webbrowser.open)
        if args.command == "brief":
            return run_brief(args, now)
        raise UsageError("commande manquante. Commandes : ce-soir, reveil, sommeil, maj, page, brief.")
    except (UsageError, ScheduleError, SleepError, NbaError, PageError, ResultsError) as error:
        print(f"Erreur : {error}", file=sys.stderr)
        return 1
