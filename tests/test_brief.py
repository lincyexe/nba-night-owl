"""Tests for `python3 -m night_owl brief`: the anti-spoiler morning brief.

The page must never contain a score, a winner or a margin, not even in its
source. Scores below are unique numbers so that any leak is detectable.
No network, no real clock.
"""

import json
import os
import re
from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from night_owl.cli import main

PARIS = ZoneInfo("Europe/Paris")
NOW = datetime(2027, 1, 21, 8, 0, tzinfo=PARIS)  # Thursday morning: brief of Wednesday night

CALENDAR = [
    # Night of Wednesday 20/01/2027 (Paris start = New York + 6 h).
    {"id": "g1", "debut": "2027-01-20T13:00", "domicile": "Knicks", "exterieur": "Celtics",
     "diffusion": "beIN Sports 1"},                                              # 19:00 Paris
    {"id": "g2", "debut": "2027-01-20T14:00", "domicile": "Heat", "exterieur": "Bulls"},   # 20:00
    {"id": "g3", "debut": "2027-01-20T15:00", "domicile": "Suns", "exterieur": "Jazz"},    # 21:00
    {"id": "g4", "debut": "2027-01-20T16:00", "domicile": "Nets", "exterieur": "Bucks"},   # 22:00
    {"id": "g5", "debut": "2027-01-20T17:00", "domicile": "Kings", "exterieur": "Hawks"},  # 23:00
    # Night of Thursday 21/01: not in this brief.
    {"id": "g6", "debut": "2027-01-21T13:00", "domicile": "Magic", "exterieur": "Spurs"},
]
RESULTS = [
    {"id": "g1", "points_domicile": 187, "points_exterieur": 143, "prolongation": False},  # 44: sans suspense
    {"id": "g2", "points_domicile": 131, "points_exterieur": 119, "prolongation": True},   # 12 + OT: serré
    {"id": "g3", "points_domicile": 118, "points_exterieur": 110, "prolongation": False},  # 8: sans suspense
    {"id": "g4", "points_domicile": 97, "points_exterieur": 104, "prolongation": False},   # 7: serré
    # g5: no result -> match reporté
    {"id": "g6", "points_domicile": 101, "points_exterieur": 101, "prolongation": False},
]
SCORES = ["187", "143", "44", "131", "119", "118", "110", "97", "104", "101"]


def project(tmp_path, monkeypatch, calendar=CALENDAR, results=RESULTS, raw_results=None):
    monkeypatch.chdir(tmp_path)
    data = tmp_path / "data"
    data.mkdir()
    if calendar is not None:
        (data / "calendrier.json").write_text(json.dumps(calendar), encoding="utf-8")
    if raw_results is not None:
        (data / "resultats.json").write_text(raw_results, encoding="utf-8")
    elif results is not None:
        (data / "resultats.json").write_text(json.dumps(results), encoding="utf-8")
    return tmp_path


def run(capsys, *args):
    code = main(["brief", *args], now=NOW)
    out = capsys.readouterr()
    return code, out.out, out.err


def brief(tmp_path, name="brief.html"):
    return (tmp_path / name).read_text(encoding="utf-8")


def assert_no_score(text):
    for score in SCORES:
        assert not re.search(rf"(?<![0-9]){score}(?![0-9])", text), f"score {score} leaked"


def cards(html):
    """(teams, label) for each game card, in page order."""
    return re.findall(r'<span class="teams">([^<]*)</span>.*?<span class="badge">([^<]*)</span>', html)


def test_brief_classifies_the_previous_night(tmp_path, monkeypatch, capsys):
    project(tmp_path, monkeypatch)
    code, out, err = run(capsys, "--date", "2027-01-21")
    assert code == 0, err
    assert out == "Brief écrit : brief.html (2 serrés, 2 sans suspense, 1 reporté).\n"
    html = brief(tmp_path)
    assert '<meta charset="utf-8">' in html
    assert "Nuit du mercredi 20/01/2027" in html
    assert cards(html) == [
        ("Bulls @ Heat", "serré"),            # 12 points but overtime
        ("Bucks @ Nets", "serré"),            # exactly 7 points
        ("Celtics @ Knicks", "sans suspense"),
        ("Jazz @ Suns", "sans suspense"),     # 8 points, no overtime
        ("Hawks @ Kings", "match reporté"),   # no result
    ]
    assert "Spurs @ Magic" not in html        # another night
    assert '<span class="time">mer. 20/01 20:00</span>' in html
    assert '<span class="tv">beIN Sports 1</span>' in html


def test_no_score_winner_or_margin_anywhere(tmp_path, monkeypatch, capsys):
    project(tmp_path, monkeypatch)
    code, out, err = run(capsys, "--date", "2027-01-21")
    assert code == 0
    html = brief(tmp_path)
    assert_no_score(html)
    assert_no_score(out + err)
    assert "prolongation" not in html.lower()  # the chief's decision: "serré" only
    for word in ("gagn", "vainqu", "victoire", "défaite", "perd"):
        assert word not in html.lower()


def test_page_does_not_depend_on_who_won(tmp_path, monkeypatch, capsys):
    project(tmp_path, monkeypatch)
    path = tmp_path / "data" / "resultats.json"
    stamp = datetime(2027, 1, 21, 6, 0, tzinfo=PARIS).timestamp()
    os.utime(path, (stamp, stamp))
    run(capsys, "--date", "2027-01-21")
    first = brief(tmp_path)
    swapped = [{**r, "points_domicile": r["points_exterieur"], "points_exterieur": r["points_domicile"]}
               for r in RESULTS]
    path.write_text(json.dumps(swapped), encoding="utf-8")
    os.utime(path, (stamp, stamp))
    run(capsys, "--date", "2027-01-21")
    assert brief(tmp_path) == first
    assert "Résultats mis à jour le 21/01/2027 à 06:00" in first


def test_static_page_without_script_or_external_resource(tmp_path, monkeypatch, capsys):
    project(tmp_path, monkeypatch)
    run(capsys, "--date", "2027-01-21")
    html = brief(tmp_path)
    assert html.startswith("<!DOCTYPE html>")
    assert "<script" not in html.lower()
    assert not re.search(r"\son[a-z]+\s*=", html, re.IGNORECASE)
    assert not re.search(r"(src|href)\s*=", html, re.IGNORECASE)
    assert "<!--" not in html


def test_team_names_are_escaped(tmp_path, monkeypatch, capsys):
    calendar = [{**CALENDAR[0], "domicile": "<b>Knicks</b>", "diffusion": "<i>tv</i>"}]
    project(tmp_path, monkeypatch, calendar=calendar, results=[RESULTS[0]])
    code, _, err = run(capsys, "--date", "2027-01-21")
    assert code == 0, err
    html = brief(tmp_path)
    assert "&lt;b&gt;Knicks&lt;/b&gt;" in html and "&lt;i&gt;tv&lt;/i&gt;" in html
    assert "<b>" not in html and "<i>" not in html


@pytest.mark.parametrize(
    ("home", "away", "overtime", "label"),
    [(100, 100, False, "serré"), (100, 93, False, "serré"), (93, 100, False, "serré"),
     (100, 92, False, "sans suspense"), (130, 100, True, "serré"), (92, 100, False, "sans suspense")],
)
def test_classification_rule(home, away, overtime, label, tmp_path, monkeypatch, capsys):
    result = {"id": "g1", "points_domicile": home, "points_exterieur": away, "prolongation": overtime}
    project(tmp_path, monkeypatch, calendar=[CALENDAR[0]], results=[result])
    run(capsys, "--date", "2027-01-21")
    assert cards(brief(tmp_path)) == [("Celtics @ Knicks", label)]


def test_default_date_is_this_morning_in_paris(tmp_path, monkeypatch, capsys):
    project(tmp_path, monkeypatch)
    code, _, _ = run(capsys)
    assert code == 0
    assert "Nuit du mercredi 20/01/2027" in brief(tmp_path)


def test_empty_night(tmp_path, monkeypatch, capsys):
    project(tmp_path, monkeypatch)
    code, out, _ = run(capsys, "--date", "2027-02-11")
    assert code == 0
    assert out == "Brief écrit : brief.html (0 serré, 0 sans suspense, 0 reporté).\n"
    assert "Aucun match la nuit du mercredi 10/02/2027." in brief(tmp_path)


def test_out_option(tmp_path, monkeypatch, capsys):
    project(tmp_path, monkeypatch)
    code, out, _ = run(capsys, "--date", "2027-01-21", "--out", "matin.html")
    assert code == 0
    assert out.startswith("Brief écrit : matin.html (")
    assert (tmp_path / "matin.html").exists()


MISSING_RESULTS = (
    'Erreur : data/resultats.json : fichier introuvable. Lancer "python3 -m night_owl maj" '
    "pour télécharger les résultats.\n"
)


@pytest.mark.parametrize(
    ("raw", "message"),
    [
        (None, MISSING_RESULTS),
        ("{pas du json", "Erreur : data/resultats.json : JSON invalide.\n"),
        ("[" * 100000 + "]" * 100000, "Erreur : data/resultats.json : JSON invalide.\n"),
        ('{"id": "g1"}', "Erreur : data/resultats.json : doit être une liste de résultats.\n"),
        ('[42]', "Erreur : data/resultats.json : résultat n°1 n'est pas un objet JSON.\n"),
        ('[{"id": "g1", "points_domicile": 187, "points_exterieur": 143}]',
         'Erreur : data/resultats.json : résultat n°1, clé "prolongation" manquante.\n'),
        ('[{"id": "", "points_domicile": 187, "points_exterieur": 143, "prolongation": false}]',
         'Erreur : data/resultats.json : résultat n°1, "id" doit être un texte non vide.\n'),
        ('[{"id": "zz", "points_domicile": 187, "points_exterieur": 143, "prolongation": false}]',
         'Erreur : data/resultats.json : résultat n°1, "id" absent du calendrier.\n'),
        ('[{"id": "g1", "points_domicile": 187, "points_exterieur": 143, "prolongation": false},'
         ' {"id": "g1", "points_domicile": 187, "points_exterieur": 143, "prolongation": false}]',
         'Erreur : data/resultats.json : résultat n°2, "id" en double.\n'),
        ('[{"id": "g1", "points_domicile": "187", "points_exterieur": 143, "prolongation": false}]',
         'Erreur : data/resultats.json : résultat n°1, "points_domicile" invalide (entier de 0 à 999 attendu).\n'),
        ('[{"id": "g1", "points_domicile": true, "points_exterieur": 143, "prolongation": false}]',
         'Erreur : data/resultats.json : résultat n°1, "points_domicile" invalide (entier de 0 à 999 attendu).\n'),
        ('[{"id": "g1", "points_domicile": 187, "points_exterieur": -143, "prolongation": false}]',
         'Erreur : data/resultats.json : résultat n°1, "points_exterieur" invalide (entier de 0 à 999 attendu).\n'),
        ('[{"id": "g1", "points_domicile": 1870, "points_exterieur": 143, "prolongation": false}]',
         'Erreur : data/resultats.json : résultat n°1, "points_domicile" invalide (entier de 0 à 999 attendu).\n'),
        ('[{"id": "g1", "points_domicile": 187.0, "points_exterieur": 143, "prolongation": false}]',
         'Erreur : data/resultats.json : résultat n°1, "points_domicile" invalide (entier de 0 à 999 attendu).\n'),
        ('[{"id": "g1", "points_domicile": 187, "points_exterieur": 143, "prolongation": 0}]',
         'Erreur : data/resultats.json : résultat n°1, "prolongation" doit être true ou false.\n'),
        ('[{"id": "g1", "points_domicile": ' + "9" * 5000 + ', "points_exterieur": 143, "prolongation": false}]',
         "Erreur : data/resultats.json : JSON invalide.\n"),
    ],
)
def test_invalid_results_are_clear_errors_without_scores(raw, message, tmp_path, monkeypatch, capsys):
    project(tmp_path, monkeypatch, results=None, raw_results=raw)
    code, out, err = run(capsys, "--date", "2027-01-21")
    assert code == 1
    assert err == message
    assert out == ""
    assert_no_score(err)
    assert not (tmp_path / "brief.html").exists()


def test_missing_calendar_is_a_clear_error(tmp_path, monkeypatch, capsys):
    project(tmp_path, monkeypatch, calendar=None)
    code, _, err = run(capsys, "--date", "2027-01-21")
    assert code == 1
    assert err == (
        'Erreur : data/calendrier.json : fichier introuvable. Lancer "python3 -m night_owl maj" '
        "pour télécharger les matchs, ou copier data/exemple/calendrier.json.\n"
    )
    assert not (tmp_path / "brief.html").exists()


@pytest.mark.parametrize(
    ("args", "message"),
    [
        (["--out", "data/calendrier.json"],
         'Erreur : fichier de sortie invalide "data/calendrier.json", il doit finir par .html.\n'),
        (["--date", "2027-02-30"], 'Erreur : date invalide "2027-02-30", format attendu AAAA-MM-JJ.\n'),
        (["--date", "0001-01-01"], "Erreur : dates hors limites pour brief.\n"),
    ],
)
def test_bad_arguments(args, message, tmp_path, monkeypatch, capsys):
    project(tmp_path, monkeypatch)
    before = (tmp_path / "data" / "calendrier.json").read_text(encoding="utf-8")
    code, _, err = run(capsys, *args)
    assert code == 1
    assert err == message
    assert (tmp_path / "data" / "calendrier.json").read_text(encoding="utf-8") == before


def test_unwritable_brief_is_a_clear_error(tmp_path, monkeypatch, capsys):
    project(tmp_path, monkeypatch)
    (tmp_path / "brief.html").mkdir()
    code, out, err = run(capsys, "--date", "2027-01-21")
    assert code == 1
    assert err == "Erreur : brief.html : écriture impossible.\n"
    assert out == ""


def test_unprintable_out_name_is_refused_without_echo(tmp_path, monkeypatch, capsys):
    project(tmp_path, monkeypatch)
    code, out, err = run(capsys, "--date", "2027-01-21", "--out", "\udcff.html")
    assert code == 1
    assert err == "Erreur : fichier de sortie invalide : nom illisible.\n"
    assert out == ""
    assert [p.name for p in tmp_path.iterdir()] == ["data"]


def test_unreadable_results_is_a_clear_error(tmp_path, monkeypatch, capsys):
    project(tmp_path, monkeypatch, results=None)
    (tmp_path / "data" / "resultats.json").mkdir()
    code, _, err = run(capsys, "--date", "2027-01-21")
    assert code == 1
    assert err == "Erreur : data/resultats.json : lecture impossible.\n"


def test_empty_results_means_every_game_is_postponed(tmp_path, monkeypatch, capsys):
    project(tmp_path, monkeypatch, results=[])
    code, out, _ = run(capsys, "--date", "2027-01-21")
    assert code == 0
    assert out == "Brief écrit : brief.html (0 serré, 0 sans suspense, 5 reportés).\n"
    assert {label for _, label in cards(brief(tmp_path))} == {"match reporté"}


def test_result_id_with_spaces_matches_its_game(tmp_path, monkeypatch, capsys):
    project(tmp_path, monkeypatch, calendar=[CALENDAR[0]], results=[{**RESULTS[0], "id": "  g1 "}])
    run(capsys, "--date", "2027-01-21")
    assert cards(brief(tmp_path)) == [("Celtics @ Knicks", "sans suspense")]



@pytest.mark.parametrize(
    "raw",
    [b'[{"id": "g1", "points_domicile": 187, ', b"[\xff]", b'[{"id": "g1", "points_domicile": 187, \xff}]'],
)
def test_broken_results_file_never_quotes_a_score(raw, tmp_path, monkeypatch, capsys):
    project(tmp_path, monkeypatch, results=None)
    (tmp_path / "data" / "resultats.json").write_bytes(raw)
    code, out, err = run(capsys, "--date", "2027-01-21")
    assert code == 1
    assert err == "Erreur : data/resultats.json : JSON invalide.\n"
    assert_no_score(out + err)


def test_hostile_away_team_with_quotes_is_escaped(tmp_path, monkeypatch, capsys):
    calendar = [{**CALENDAR[0], "exterieur": '<img src=x onerror="alert(1)">'}]
    project(tmp_path, monkeypatch, calendar=calendar, results=[RESULTS[0]])
    run(capsys, "--date", "2027-01-21")
    html = brief(tmp_path)
    assert "&lt;img src=x onerror=&quot;alert(1)&quot;&gt;" in html
    assert "<img" not in html


def test_two_tight_games_look_the_same_whatever_the_margin(tmp_path, monkeypatch, capsys):
    stamp = datetime(2027, 1, 21, 6, 0, tzinfo=PARIS).timestamp()
    pages = []
    for home, away, overtime in [(100, 93, False), (130, 118, True)]:
        sub = tmp_path / f"case{len(pages)}"
        sub.mkdir()
        result = {"id": "g1", "points_domicile": home, "points_exterieur": away, "prolongation": overtime}
        project(sub, monkeypatch, calendar=[CALENDAR[0]], results=[result])
        os.utime(sub / "data" / "resultats.json", (stamp, stamp))
        run(capsys, "--date", "2027-01-21")
        pages.append(brief(sub))
    assert pages[0] == pages[1]


def test_game_after_midnight_belongs_to_the_previous_night(tmp_path, monkeypatch, capsys):
    late = {"id": "g7", "debut": "2027-01-20T19:30", "domicile": "Lakers", "exterieur": "Clippers"}
    project(tmp_path, monkeypatch, calendar=[late], results=[{**RESULTS[0], "id": "g7"}])
    run(capsys, "--date", "2027-01-21")
    html = brief(tmp_path)
    assert '<span class="time">jeu. 21/01 01:30</span>' in html
    assert cards(html) == [("Clippers @ Lakers", "sans suspense")]
