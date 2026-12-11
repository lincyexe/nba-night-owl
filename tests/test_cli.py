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


def test_ce_soir_without_reglages_prints_default_notice_and_verdicts(tmp_path):
    calendar = [
        {"id": "early", "debut": "2027-01-20T13:00", "domicile": "Knicks", "exterieur": "Celtics",
         "diffusion": "beIN Sports 1"},
        {"id": "late", "debut": "2027-01-20T22:00", "domicile": "Warriors", "exterieur": "Lakers"},
    ]
    result = run_cli(["ce-soir", "--date", "2027-01-20"], make_project(tmp_path, calendar))
    assert result.returncode == 0, result.stderr
    assert "réglages par défaut utilisés" in result.stderr
    assert "mer. 20/01 19:00  Celtics @ Knicks - beIN Sports 1 - en direct" in result.stdout
    assert "jeu. 21/01 04:00  Lakers @ Warriors - diffuseur inconnu - replay" in result.stdout


def test_ce_soir_with_reglages_uses_them_without_default_notice(tmp_path):
    project = make_project(tmp_path)
    reglages = {
        "reveil": {
            "lundi": "07:30",
            "mardi": "07:30",
            "mercredi": "07:30",
            "jeudi": "12:00",
            "vendredi": "07:30",
            "samedi": "09:00",
            "dimanche": "09:00",
        },
        "sommeil_min_heures": 7,
    }
    (project / "reglages.json").write_text(json.dumps(reglages), encoding="utf-8")
    result = run_cli(["ce-soir", "--date", "2027-01-20"], project)
    assert result.returncode == 0, result.stderr
    assert "réglages par défaut utilisés" not in result.stderr
    assert "jeu. 21/01 01:30  Celtics @ Knicks - beIN Sports 1 - en direct" in result.stdout
    assert "jeu. 21/01 04:00  Lakers @ Warriors - diffuseur inconnu - replay" in result.stdout


def test_ce_soir_with_invalid_reglages_exits_1_without_traceback(tmp_path):
    project = make_project(tmp_path)
    (project / "reglages.json").write_text("{", encoding="utf-8")
    result = run_cli(["ce-soir", "--date", "2027-01-20"], project)
    assert result.returncode == 1
    assert "JSON invalide" in result.stderr
    assert "Traceback" not in result.stderr


def test_reveil_creates_and_updates_reglages(tmp_path):
    project = make_project(tmp_path)
    result = run_cli(["reveil", "lundi", "07:30"], project)
    assert result.returncode == 0, result.stderr
    assert "lundi" in result.stdout and "07:30" in result.stdout
    saved = json.loads((project / "reglages.json").read_text(encoding="utf-8"))
    assert saved["reveil"]["lundi"] == "07:30"
    assert saved["reveil"]["samedi"] == "09:00"
    assert saved["sommeil_min_heures"] == 7

    result2 = run_cli(["reveil", "mardi", "08:15"], project)
    assert result2.returncode == 0, result2.stderr
    saved2 = json.loads((project / "reglages.json").read_text(encoding="utf-8"))
    assert saved2["reveil"]["lundi"] == "07:30"
    assert saved2["reveil"]["mardi"] == "08:15"


def test_reveil_unknown_day_exits_1_with_message(tmp_path):
    project = make_project(tmp_path)
    result = run_cli(["reveil", "lundii", "07:30"], project)
    assert result.returncode == 1
    assert "jour inconnu" in result.stderr
    assert "Traceback" not in result.stderr
    assert not (project / "reglages.json").exists()


def test_reveil_bad_time_exits_1_with_message(tmp_path):
    project = make_project(tmp_path)
    result = run_cli(["reveil", "lundi", "7:30"], project)
    assert result.returncode == 1
    assert "heure de réveil invalide" in result.stderr
    assert "Traceback" not in result.stderr


def test_sommeil_creates_and_updates_reglages(tmp_path):
    project = make_project(tmp_path)
    result = run_cli(["sommeil", "8"], project)
    assert result.returncode == 0, result.stderr
    assert "8 h" in result.stdout
    saved = json.loads((project / "reglages.json").read_text(encoding="utf-8"))
    assert saved["sommeil_min_heures"] == 8
    assert saved["reveil"]["lundi"] == "07:30"

    result2 = run_cli(["sommeil", "7.5"], project)
    assert result2.returncode == 0, result2.stderr
    saved2 = json.loads((project / "reglages.json").read_text(encoding="utf-8"))
    assert saved2["sommeil_min_heures"] == 7.5


def test_sommeil_invalid_value_exits_1_with_message(tmp_path):
    project = make_project(tmp_path)
    for bad in ("0", "-2", "25", "abc"):
        result = run_cli(["sommeil", bad], project)
        assert result.returncode == 1
        assert "durée de sommeil invalide" in result.stderr
        assert "Traceback" not in result.stderr
    assert not (project / "reglages.json").exists()


def test_reveil_does_not_overwrite_corrupt_reglages(tmp_path):
    project = make_project(tmp_path)
    (project / "reglages.json").write_text("{", encoding="utf-8")
    result = run_cli(["reveil", "lundi", "08:00"], project)
    assert result.returncode == 1
    assert "JSON invalide" in result.stderr
    assert "Traceback" not in result.stderr
    assert (project / "reglages.json").read_text(encoding="utf-8") == "{"


def test_date_with_non_latin_digits_is_rejected(tmp_path):
    result = run_cli(["ce-soir", "--date", "٢٠٢٧-01-20"], make_project(tmp_path))
    assert result.returncode == 1
    assert "date invalide" in result.stderr


def test_missing_calendar_suggests_maj(tmp_path):
    result = run_cli(["ce-soir", "--date", "2027-01-20"], make_project(tmp_path, calendar=None))
    assert result.returncode == 1
    assert result.stderr == (
        'Erreur : data/calendrier.json : fichier introuvable. Lancer "python3 -m night_owl maj" '
        "pour télécharger les matchs, ou copier data/exemple/calendrier.json.\n"
    )


import pytest


@pytest.mark.parametrize("key", ["id", "domicile", "exterieur", "diffusion"])
def test_lone_surrogate_in_calendar_is_a_clear_error(key, tmp_path):
    # "\ud800" is valid JSON but cannot be printed or written as UTF-8.
    project = make_project(tmp_path, calendar=None)
    (project / "data").mkdir()
    game = '{"id": "m1", "debut": "2027-01-20T13:00", "domicile": "Knicks", "exterieur": "Celtics", "diffusion": "beIN"}'
    game = game.replace(f'"{key}": "', f'"{key}": "K\\ud800', 1)
    (project / "data" / "calendrier.json").write_text(f"[{game}]", encoding="utf-8")
    result = run_cli(["ce-soir", "--date", "2027-01-20"], project)
    assert result.returncode == 1
    label = "match n°1" if key == "id" else "match m1"
    assert result.stderr == (
        f'Erreur : data/calendrier.json : {label}, "{key}" contient un caractère invalide.\n'
    )


def test_lone_surrogate_id_with_missing_key_is_a_clear_error(tmp_path):
    project = make_project(tmp_path, calendar=None)
    (project / "data").mkdir()
    (project / "data" / "calendrier.json").write_text('[{"id": "K\\ud800"}]', encoding="utf-8")
    result = run_cli(["ce-soir", "--date", "2027-01-20"], project)
    assert result.returncode == 1
    assert result.stderr == 'Erreur : data/calendrier.json : match n°1, clé "debut" manquante.\n'

