"""Tests for the command line: python3 -m night_owl ce-soir."""

import json
import os
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from night_owl.cli import main

ROOT = Path(__file__).resolve().parent.parent
PARIS = ZoneInfo("Europe/Paris")

CALENDAR = [
    {"id": "m1", "debut": "2027-01-20T19:30", "domicile": "Knicks", "exterieur": "Celtics",
     "diffusion": "beIN Sports 1"},
    {"id": "m2", "debut": "2027-01-20T22:00", "domicile": "Warriors", "exterieur": "Lakers"},
]


def make_project(tmp_path, calendar=CALENDAR):
    if calendar is not None:
        (tmp_path / "data").mkdir()
        (tmp_path / "data" / "calendrier.json").write_text(json.dumps(calendar), encoding="utf-8")
    return tmp_path


def run_cli(args, cwd):
    env = dict(os.environ, PYTHONPATH=str(ROOT))
    return subprocess.run(
        [sys.executable, "-m", "night_owl", *args],
        capture_output=True, text=True, cwd=cwd, env=env,
    )


def test_ce_soir_lists_games_in_paris_time(tmp_path):
    result = run_cli(["ce-soir", "--date", "2027-01-20"], make_project(tmp_path))
    assert result.returncode == 0, result.stderr
    assert "Nuit du mercredi 20/01/2027" in result.stdout
    assert "jeu. 21/01 01:30  Celtics @ Knicks - beIN Sports 1" in result.stdout
    assert "jeu. 21/01 04:00  Lakers @ Warriors - diffuseur inconnu" in result.stdout


def test_empty_night_says_so(tmp_path):
    result = run_cli(["ce-soir", "--date", "2027-02-10"], make_project(tmp_path))
    assert result.returncode == 0, result.stderr
    assert "Aucun match la nuit du mercredi 10/02/2027." in result.stdout


def test_bad_date_is_exit_1_without_traceback(tmp_path):
    result = run_cli(["ce-soir", "--date", "2027-13-01"], make_project(tmp_path))
    assert result.returncode == 1
    assert "date invalide" in result.stderr
    assert "Traceback" not in result.stderr


def test_missing_calendar_is_exit_1(tmp_path):
    result = run_cli(["ce-soir", "--date", "2027-01-20"], make_project(tmp_path, calendar=None))
    assert result.returncode == 1
    assert "introuvable" in result.stderr
    assert "Traceback" not in result.stderr


def test_march_dst_line_in_cli(tmp_path):
    calendar = [{"id": "m9", "debut": "2027-03-17T19:30", "domicile": "Nuggets", "exterieur": "Suns"}]
    result = run_cli(["ce-soir", "--date", "2027-03-17"], make_project(tmp_path, calendar))
    assert result.returncode == 0, result.stderr
    assert "jeu. 18/03 00:30  Suns @ Nuggets - diffuseur inconnu" in result.stdout


def test_no_command_is_exit_1(tmp_path):
    result = run_cli([], make_project(tmp_path))
    assert result.returncode == 1
    assert "commande manquante" in result.stderr
    assert "Traceback" not in result.stderr


def test_unknown_command_is_exit_1(tmp_path):
    result = run_cli(["demain"], make_project(tmp_path))
    assert result.returncode == 1
    assert "choix invalide" in result.stderr
    assert "Traceback" not in result.stderr


def test_unknown_option_message_is_in_french(tmp_path):
    result = run_cli(["ce-soir", "--foo"], make_project(tmp_path))
    assert result.returncode == 1
    assert "arguments inconnus" in result.stderr


def test_extreme_date_is_exit_1_without_traceback(tmp_path):
    result = run_cli(["ce-soir", "--date", "9999-12-31"], make_project(tmp_path))
    assert result.returncode == 1
    assert "date invalide" in result.stderr
    assert "Traceback" not in result.stderr


def test_empty_date_is_rejected(tmp_path):
    result = run_cli(["ce-soir", "--date="], make_project(tmp_path))
    assert result.returncode == 1
    assert "date invalide" in result.stderr


def test_compact_date_is_rejected(tmp_path):
    # date.fromisoformat alone would accept 20270120.
    result = run_cli(["ce-soir", "--date", "20270120"], make_project(tmp_path))
    assert result.returncode == 1
    assert "date invalide" in result.stderr


def test_default_date_is_today_in_paris(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(make_project(tmp_path))
    now = datetime(2027, 1, 20, 23, 0, tzinfo=PARIS)
    assert main(["ce-soir"], now=now) == 0
    assert "Nuit du mercredi 20/01/2027" in capsys.readouterr().out


def test_default_date_uses_paris_date_not_utc(tmp_path, monkeypatch, capsys):
    # 00:30 in Paris on 21/01 is still 20/01 in UTC: the Paris date wins.
    monkeypatch.chdir(make_project(tmp_path))
    now = datetime(2027, 1, 20, 23, 30, tzinfo=ZoneInfo("UTC"))
    assert main(["ce-soir"], now=now) == 0
    assert "la nuit du jeudi 21/01/2027" in capsys.readouterr().out.lower()
