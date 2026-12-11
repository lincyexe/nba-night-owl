"""Tests for `python3 -m night_owl page`: the nights as a static local web page.

No network, no real browser (a fake `browser_open` is injected), no real clock.
"""

import json
import os
import re
from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from night_owl.cli import main

PARIS = ZoneInfo("Europe/Paris")
NOW = datetime(2027, 1, 20, 12, 0, tzinfo=PARIS)

CALENDAR = [
    # Wednesday 20/01 22:00 New York = Thursday 04:00 Paris: ends 06:30, wake 07:30 -> replay.
    {"id": "m2", "debut": "2027-01-20T22:00", "domicile": "Warriors", "exterieur": "Lakers"},
    # Wednesday 20/01 13:00 New York = 19:00 Paris: ends 21:30 -> en direct.
    {"id": "m1", "debut": "2027-01-20T13:00", "domicile": "Knicks", "exterieur": "Celtics",
     "diffusion": "beIN Sports 1"},
]
RESULTS = [{"id": "m1", "points_domicile": 187, "points_exterieur": 143, "prolongation": False}]


class FakeBrowser:
    def __init__(self):
        self.urls = []

    def __call__(self, url):
        self.urls.append(url)
        return True


def project(tmp_path, monkeypatch, calendar=CALENDAR, settings=None):
    monkeypatch.chdir(tmp_path)
    data = tmp_path / "data"
    data.mkdir()
    if calendar is not None:
        (data / "calendrier.json").write_text(json.dumps(calendar), encoding="utf-8")
        stamp = datetime(2027, 1, 20, 9, 15, tzinfo=PARIS).timestamp()
        os.utime(data / "calendrier.json", (stamp, stamp))
    (data / "resultats.json").write_text(json.dumps(RESULTS), encoding="utf-8")
    if settings is not None:
        (tmp_path / "reglages.json").write_text(json.dumps(settings), encoding="utf-8")
    return tmp_path


def run_page(capsys, *args, browser=None):
    browser = browser or FakeBrowser()
    code = main(["page", *args], now=NOW, browser_open=browser)
    out = capsys.readouterr()
    return code, out.out, out.err, browser


def page_text(tmp_path, name="night-owl.html"):
    return (tmp_path / name).read_text(encoding="utf-8")


def test_page_lists_games_with_paris_time_broadcaster_and_verdict(tmp_path, monkeypatch, capsys):
    project(tmp_path, monkeypatch)
    code, out, err, _ = run_page(capsys, "--date", "2027-01-20", "--jours", "1")
    assert code == 0, err
    html = page_text(tmp_path)
    assert "Nuit du mercredi 20/01/2027" in html
    first, second = html.index("Celtics @ Knicks"), html.index("Lakers @ Warriors")
    assert first < second  # ordered by start time
    assert '<span class="time">mer. 20/01 19:00</span>' in html
    assert '<span class="time">jeu. 21/01 04:00</span>' in html
    assert '<span class="tv">beIN Sports 1</span>' in html
    assert '<span class="tv">diffuseur inconnu</span>' in html
    assert '<span class="badge">en direct</span>' in html
    assert '<span class="badge">replay</span>' in html
    assert "1 en direct, 1 replay" in html
    assert out == "Page écrite : night-owl.html\n"


def test_page_is_static_utf8_and_self_contained(tmp_path, monkeypatch, capsys):
    project(tmp_path, monkeypatch)
    run_page(capsys, "--date", "2027-01-20")
    html = page_text(tmp_path)
    assert html.startswith("<!DOCTYPE html>")
    assert '<meta charset="utf-8">' in html
    assert "<script" not in html.lower()
    assert not re.search(r"\son[a-z]+\s*=", html, re.IGNORECASE)  # no event handler attributes
    assert not re.search(r"(src|href)\s*=", html, re.IGNORECASE)  # no external resource


def test_page_never_contains_a_score(tmp_path, monkeypatch, capsys):
    project(tmp_path, monkeypatch)
    run_page(capsys, "--date", "2027-01-20")
    html = page_text(tmp_path)
    assert "187" not in html and "143" not in html and "44" not in html


def test_page_works_even_with_unreadable_results(tmp_path, monkeypatch, capsys):
    # Proves the page never opens resultats.json (it would fail on invalid JSON).
    project(tmp_path, monkeypatch)
    (tmp_path / "data" / "resultats.json").write_text("{pas du json", encoding="utf-8")
    code, _, err, _ = run_page(capsys, "--date", "2027-01-20")
    assert code == 0, err


@pytest.mark.parametrize("target", ["data/calendrier.json", "reglages.json", "", ".", "page", ".html"])
def test_out_must_be_an_html_file(target, tmp_path, monkeypatch, capsys):
    project(tmp_path, monkeypatch)
    before = page_text(tmp_path, "data/calendrier.json")
    code, out, err, browser = run_page(capsys, "--date", "2027-01-20", "--out", target)
    assert code == 1
    assert err == f'Erreur : fichier de sortie invalide "{target}", il doit finir par .html.\n'
    assert out == "" and browser.urls == []
    assert page_text(tmp_path, "data/calendrier.json") == before


def test_team_and_broadcaster_names_are_escaped(tmp_path, monkeypatch, capsys):
    hostile = [{"id": "x1", "debut": "2027-01-20T13:00", "domicile": "<b>Knicks</b>",
                "exterieur": "Celtics", "diffusion": "<script>alert(1)</script>"}]
    project(tmp_path, monkeypatch, calendar=hostile)
    code, _, err, _ = run_page(capsys, "--date", "2027-01-20", "--jours", "1")
    assert code == 0, err
    html = page_text(tmp_path)
    assert "&lt;b&gt;Knicks&lt;/b&gt;" in html
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in html
    assert "<b>" not in html and "<script" not in html


def test_default_settings_are_announced(tmp_path, monkeypatch, capsys):
    project(tmp_path, monkeypatch)
    code, _, err, _ = run_page(capsys, "--date", "2027-01-20")
    assert code == 0
    assert err == "réglages par défaut utilisés\n"
    html = page_text(tmp_path)
    assert "réglages par défaut utilisés" in html
    assert "lun. 07:30" in html and "sam. 09:00" in html
    assert "Sommeil minimum : 7 h" in html
    assert "7.0" not in html
    assert "Matchs mis à jour le 20/01/2027 à 09:15" in html


def test_personal_settings_are_used(tmp_path, monkeypatch, capsys):
    # Wake 10:00: the 19:00 game ends 21:30 (12 h 30 of sleep), the 04:00 one ends 06:30 (3 h 30).
    settings = {"reveil": {d: "10:00" for d in
                           ("lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche")},
                "sommeil_min_heures": 12.75}
    project(tmp_path, monkeypatch, settings=settings)
    code, _, err, _ = run_page(capsys, "--date", "2027-01-20", "--jours", "1")
    assert code == 0 and err == ""
    html = page_text(tmp_path)
    assert "réglages par défaut" not in html
    assert "Sommeil minimum : 12,75 h" in html
    assert "lun. 10:00" in html
    assert "0 en direct, 2 replay" in html


def test_seven_nights_by_default_with_empty_ones(tmp_path, monkeypatch, capsys):
    project(tmp_path, monkeypatch)
    run_page(capsys, "--date", "2027-01-20")
    html = page_text(tmp_path)
    assert html.count("<h2>") == 7
    assert "Nuit du mardi 26/01/2027" in html
    assert html.count('<p class="empty">Aucun match</p>') == 6


def test_default_date_is_today_in_paris(tmp_path, monkeypatch, capsys):
    project(tmp_path, monkeypatch)
    run_page(capsys, "--jours", "1")
    assert "Nuit du mercredi 20/01/2027" in page_text(tmp_path)


def test_out_option_and_browser_opening(tmp_path, monkeypatch, capsys):
    project(tmp_path, monkeypatch)
    code, out, _, browser = run_page(capsys, "--date", "2027-01-20", "--out", "soir.html")
    assert code == 0
    assert out == "Page écrite : soir.html\n"
    assert browser.urls == [(tmp_path / "soir.html").resolve().as_uri()]


def test_no_browser_with_sans_ouvrir(tmp_path, monkeypatch, capsys):
    project(tmp_path, monkeypatch)
    code, _, _, browser = run_page(capsys, "--date", "2027-01-20", "--sans-ouvrir")
    assert code == 0
    assert browser.urls == []
    assert (tmp_path / "night-owl.html").exists()


def test_browser_failure_is_not_an_error(tmp_path, monkeypatch, capsys):
    project(tmp_path, monkeypatch)
    code, out, _, _ = run_page(capsys, "--date", "2027-01-20", browser=lambda url: False)
    assert code == 0
    assert out == "Page écrite : night-owl.html\nOuvre-la dans ton navigateur (navigateur introuvable).\n"


def test_missing_calendar_writes_nothing(tmp_path, monkeypatch, capsys):
    project(tmp_path, monkeypatch, calendar=None)
    code, out, err, browser = run_page(capsys, "--date", "2027-01-20")
    assert code == 1
    assert err == (
        'Erreur : data/calendrier.json : fichier introuvable. Lancer "python3 -m night_owl maj" '
        "pour télécharger les matchs, ou copier data/exemple/calendrier.json.\n"
    )
    assert out == "" and browser.urls == []
    assert not (tmp_path / "night-owl.html").exists()


@pytest.mark.parametrize(
    ("args", "message"),
    [
        (["--jours", "0"], 'Erreur : nombre de jours invalide "0", attendu un entier de 1 à 31.\n'),
        (["--jours", "32"], 'Erreur : nombre de jours invalide "32", attendu un entier de 1 à 31.\n'),
        (["--date", "2027-02-30"], 'Erreur : date invalide "2027-02-30", format attendu AAAA-MM-JJ.\n'),
        (["--date", "9999-12-28", "--jours", "5"], "Erreur : dates hors limites pour page.\n"),
    ],
)
def test_bad_arguments_are_clear_errors(args, message, tmp_path, monkeypatch, capsys):
    project(tmp_path, monkeypatch)
    code, _, err, _ = run_page(capsys, *args)
    assert code == 1
    assert err == message


def test_unwritable_output_is_a_clear_error(tmp_path, monkeypatch, capsys):
    project(tmp_path, monkeypatch)
    (tmp_path / "dossier.html").mkdir()
    code, _, err, browser = run_page(capsys, "--date", "2027-01-20", "--out", "dossier.html")
    assert code == 1
    assert err == "réglages par défaut utilisés\nErreur : dossier.html : écriture impossible.\n"
    assert browser.urls == []
    assert [p.name for p in tmp_path.iterdir() if p.name.startswith(".")] == []


def test_hostile_away_team_with_quotes_and_style_end_is_escaped(tmp_path, monkeypatch, capsys):
    hostile = [{"id": "x2", "debut": "2027-01-20T13:00", "domicile": "Knicks",
                "exterieur": "</style><img src=x onerror=alert(1)> \"A\" & 'B'"}]
    project(tmp_path, monkeypatch, calendar=hostile)
    code, _, err, _ = run_page(capsys, "--date", "2027-01-20", "--jours", "1")
    assert code == 0, err
    html = page_text(tmp_path)
    assert "&lt;/style&gt;&lt;img src=x onerror=alert(1)&gt; &quot;A&quot; &amp; &#x27;B&#x27;" in html
    assert html.count("</style>") == 1 and "<img" not in html


@pytest.mark.parametrize("name", ["a\x00b.html", "\udcff.html", "a\nb.html", "a\x1bb.html", "a\u202eb.html"])
def test_unprintable_out_name_is_refused_without_echo(name, tmp_path, monkeypatch, capsys):
    project(tmp_path, monkeypatch)
    code, out, err, browser = run_page(capsys, "--date", "2027-01-20", "--out", name)
    assert code == 1
    assert err == "Erreur : fichier de sortie invalide : nom illisible.\n"
    assert out == "" and browser.urls == []
    assert [p.name for p in tmp_path.iterdir()] == ["data"]


def test_out_with_spaces_and_url_characters_opens_the_right_file(tmp_path, monkeypatch, capsys):
    project(tmp_path, monkeypatch)
    code, _, _, browser = run_page(capsys, "--date", "2027-01-20", "--out", "ma page #1 ?.html")
    assert code == 0
    assert browser.urls == [(tmp_path / "ma page #1 ?.html").resolve().as_uri()]
    assert "%20" in browser.urls[0] and "%23" in browser.urls[0] and "%3F" in browser.urls[0]


@pytest.mark.parametrize("error", [OSError("boom"), RuntimeError("boom")])
def test_browser_crash_is_not_an_error(error, tmp_path, monkeypatch, capsys):
    project(tmp_path, monkeypatch)

    def crashing(url):
        raise error

    code, out, _, _ = run_page(capsys, "--date", "2027-01-20", browser=crashing)
    assert code == 0
    assert out == "Page écrite : night-owl.html\nOuvre-la dans ton navigateur (navigateur introuvable).\n"


def test_unreadable_update_time_is_left_out(tmp_path, monkeypatch, capsys):
    project(tmp_path, monkeypatch)

    import night_owl.cli as cli
    monkeypatch.setattr(cli, "_update_time", lambda path: None)
    code, _, err, _ = run_page(capsys, "--date", "2027-01-20")
    assert code == 0, err
    assert "Matchs mis à jour" not in page_text(tmp_path)


@pytest.mark.parametrize("stamp", [3e11, 1e20])
def test_update_time_out_of_range_gives_none(stamp, tmp_path):
    from night_owl.cli import _update_time

    class FakePath:
        def stat(self):
            class Result:
                st_mtime = stamp
            return Result()

    assert _update_time(FakePath()) is None
