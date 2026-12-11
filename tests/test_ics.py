"""Tests for `ce-soir --ics`: the "en direct" games as an iCalendar file (RFC 5545).

No network, no real clock: `now` is passed to main().
"""

import json
from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from night_owl.cli import main

PARIS = ZoneInfo("Europe/Paris")
NOW = datetime(2027, 1, 20, 12, 0, tzinfo=PARIS)  # DTSTAMP 20270120T110000Z

CALENDAR = [
    # 13:00 New York = 19:00 Paris, ends 21:30, wake Thursday 07:30 -> en direct.
    {"id": "m1", "debut": "2027-01-20T13:00", "domicile": "Knicks", "exterieur": "Celtics",
     "diffusion": "beIN Sports 1"},
    # 22:00 New York = 04:00 Paris, ends 06:30, wake 07:30 -> replay.
    {"id": "m2", "debut": "2027-01-20T22:00", "domicile": "Warriors", "exterieur": "Lakers"},
    # 17/03/2027 13:00 New York (summer time since 14/03) = 17:00Z = 18:00 Paris -> en direct.
    {"id": "m3", "debut": "2027-03-17T13:00", "domicile": "Heat", "exterieur": "Bulls"},
]
RESULTS = [{"id": "m1", "points_domicile": 187, "points_exterieur": 143, "prolongation": False}]


def project(tmp_path, monkeypatch, calendar=CALENDAR):
    monkeypatch.chdir(tmp_path)
    data = tmp_path / "data"
    data.mkdir()
    if calendar is not None:
        (data / "calendrier.json").write_text(json.dumps(calendar), encoding="utf-8")
    (data / "resultats.json").write_text(json.dumps(RESULTS), encoding="utf-8")
    return tmp_path


def run(capsys, *args):
    code = main(["ce-soir", *args], now=NOW)
    out = capsys.readouterr()
    return code, out.out, out.err


def ics(tmp_path, name="soiree.ics"):
    return (tmp_path / name).read_bytes().decode("utf-8")


def unfolded_lines(content):
    return content.replace("\r\n ", "").split("\r\n")[:-1]


def test_one_vevent_per_live_game_and_none_for_replays(tmp_path, monkeypatch, capsys):
    project(tmp_path, monkeypatch)
    code, out, err = run(capsys, "--date", "2027-01-20", "--ics", "soiree.ics")
    assert code == 0, err
    assert "mer. 20/01 19:00  Celtics @ Knicks - beIN Sports 1 - en direct" in out
    assert out.endswith("Agenda écrit : soiree.ics (1 match en direct).\n")
    lines = unfolded_lines(ics(tmp_path))
    assert lines[0] == "BEGIN:VCALENDAR" and lines[-1] == "END:VCALENDAR"
    assert "VERSION:2.0" in lines and "PRODID:-//NBA Night Owl//FR" in lines
    assert lines.count("BEGIN:VEVENT") == 1 and lines.count("END:VEVENT") == 1
    assert "UID:m1@night-owl" in lines
    assert "UID:m2@night-owl" not in lines
    assert "SUMMARY:Celtics @ Knicks" in lines
    assert "DTSTART:20270120T180000Z" in lines
    assert "DTEND:20270120T203000Z" in lines
    assert "DTSTAMP:20270120T110000Z" in lines
    assert "DESCRIPTION:Où regarder : beIN Sports 1." in lines


def test_reminder_15_minutes_before_each_live_game(tmp_path, monkeypatch, capsys):
    project(tmp_path, monkeypatch)
    run(capsys, "--date", "2027-01-20", "--ics", "soiree.ics")
    lines = unfolded_lines(ics(tmp_path))
    assert lines.count("BEGIN:VALARM") == lines.count("BEGIN:VEVENT") == 1
    assert "TRIGGER:-PT15M" in lines
    assert "ACTION:DISPLAY" in lines
    assert "DESCRIPTION:Celtics @ Knicks dans 15 minutes" in lines
    # The alarm sits inside the event.
    stack = []
    for line in lines:
        if line.startswith("BEGIN:"):
            if line == "BEGIN:VALARM":
                assert stack[-1] == "VEVENT"
            stack.append(line[6:])
        elif line.startswith("END:"):
            assert stack.pop() == line[4:]
    assert stack == []


def test_summer_time_gap_start_is_correct_utc(tmp_path, monkeypatch, capsys):
    project(tmp_path, monkeypatch)
    code, _, err = run(capsys, "--date", "2027-03-17", "--ics", "mars.ics")
    assert code == 0, err
    lines = unfolded_lines(ics(tmp_path, "mars.ics"))
    assert "DTSTART:20270317T170000Z" in lines
    assert "DTEND:20270317T193000Z" in lines
    assert "DESCRIPTION:Où regarder : diffuseur inconnu." in lines


def test_every_line_ends_with_crlf_and_is_at_most_75_octets(tmp_path, monkeypatch, capsys):
    long_name = "Chaîne télé très très longue " * 6
    calendar = [{**CALENDAR[0], "diffusion": long_name.strip()}]
    project(tmp_path, monkeypatch, calendar=calendar)
    run(capsys, "--date", "2027-01-20", "--ics", "soiree.ics")
    raw = (tmp_path / "soiree.ics").read_bytes()
    assert raw.endswith(b"\r\n")
    for line in raw.split(b"\r\n")[:-1]:
        assert b"\n" not in line and b"\r" not in line
        assert len(line) <= 75
        line.decode("utf-8")  # never cut inside a UTF-8 character
    assert f"DESCRIPTION:Où regarder : {long_name.strip()}." in unfolded_lines(raw.decode("utf-8"))


def test_text_is_escaped_and_newlines_cannot_inject_properties(tmp_path, monkeypatch, capsys):
    calendar = [{**CALENDAR[0], "domicile": "A,B;C\\D", "exterieur": "X\nEND:VEVENT\r\nBEGIN:VEVENT"}]
    project(tmp_path, monkeypatch, calendar=calendar)
    code, _, err = run(capsys, "--date", "2027-01-20", "--ics", "soiree.ics")
    assert code == 0, err
    lines = unfolded_lines(ics(tmp_path))
    assert lines.count("BEGIN:VEVENT") == 1 and lines.count("END:VEVENT") == 1
    assert "SUMMARY:X\\nEND:VEVENT\\nBEGIN:VEVENT @ A\\,B\\;C\\\\D" in lines


def test_night_without_live_game_gives_an_empty_calendar(tmp_path, monkeypatch, capsys):
    project(tmp_path, monkeypatch, calendar=[CALENDAR[1]])
    code, out, _ = run(capsys, "--date", "2027-01-20", "--ics", "soiree.ics")
    assert code == 0
    assert out.endswith("Agenda écrit : soiree.ics (0 match en direct).\n")
    lines = unfolded_lines(ics(tmp_path))
    assert lines[0] == "BEGIN:VCALENDAR" and lines[-1] == "END:VCALENDAR"
    assert "BEGIN:VEVENT" not in lines


def test_plural_message(tmp_path, monkeypatch, capsys):
    second = {**CALENDAR[0], "id": "m9", "debut": "2027-01-20T13:30"}
    project(tmp_path, monkeypatch, calendar=[CALENDAR[0], second])
    _, out, _ = run(capsys, "--date", "2027-01-20", "--ics", "soiree.ics")
    assert out.endswith("Agenda écrit : soiree.ics (2 matchs en direct).\n")


def test_no_score_in_the_calendar_file(tmp_path, monkeypatch, capsys):
    project(tmp_path, monkeypatch)
    run(capsys, "--date", "2027-01-20", "--ics", "soiree.ics")
    content = ics(tmp_path)
    assert "187" not in content and "143" not in content and "44" not in content


def test_without_ics_nothing_is_written(tmp_path, monkeypatch, capsys):
    project(tmp_path, monkeypatch)
    code, out, _ = run(capsys, "--date", "2027-01-20")
    assert code == 0
    assert "Agenda" not in out
    assert not list(tmp_path.glob("*.ics"))


@pytest.mark.parametrize("target", ["data/calendrier.json", "", ".", "x.txt", ".ics"])
def test_ics_must_be_an_ics_file(target, tmp_path, monkeypatch, capsys):
    project(tmp_path, monkeypatch)
    before = (tmp_path / "data" / "calendrier.json").read_text(encoding="utf-8")
    code, out, err = run(capsys, "--date", "2027-01-20", "--ics", target)
    assert code == 1
    assert err == f'Erreur : fichier agenda invalide "{target}", il doit finir par .ics.\n'
    assert out == ""
    assert (tmp_path / "data" / "calendrier.json").read_text(encoding="utf-8") == before


def test_missing_calendar_writes_no_ics(tmp_path, monkeypatch, capsys):
    project(tmp_path, monkeypatch, calendar=None)
    code, _, err = run(capsys, "--date", "2027-01-20", "--ics", "soiree.ics")
    assert code == 1
    assert err.startswith("Erreur : data/calendrier.json : fichier introuvable.")
    assert not (tmp_path / "soiree.ics").exists()


def test_unwritable_ics_is_a_clear_error(tmp_path, monkeypatch, capsys):
    project(tmp_path, monkeypatch)
    (tmp_path / "soiree.ics").mkdir()
    code, out, err = run(capsys, "--date", "2027-01-20", "--ics", "soiree.ics")
    assert code == 1
    assert err == "réglages par défaut utilisés\nErreur : soiree.ics : écriture impossible.\n"
    assert out == ""
    assert [p.name for p in tmp_path.iterdir() if p.name.startswith(".")] == []


def test_every_live_game_gets_its_event_and_reminder(tmp_path, monkeypatch, capsys):
    second = {**CALENDAR[0], "id": "m9", "debut": "2027-01-20T13:30", "domicile": "Nets",
              "exterieur": "Bucks"}
    project(tmp_path, monkeypatch, calendar=[CALENDAR[0], CALENDAR[1], second])
    code, _, err = run(capsys, "--date", "2027-01-20", "--ics", "soiree.ics")
    assert code == 0, err
    lines = unfolded_lines(ics(tmp_path))
    assert lines.count("BEGIN:VEVENT") == 2 and lines.count("BEGIN:VALARM") == 2
    assert lines.count("TRIGGER:-PT15M") == 2
    assert "UID:m1@night-owl" in lines and "UID:m9@night-owl" in lines
    assert "UID:m2@night-owl" not in lines
    assert "DESCRIPTION:Bucks @ Nets dans 15 minutes" in lines


def test_game_across_the_paris_summer_time_change(tmp_path, monkeypatch, capsys):
    # 27/03/2027 20:00 New York = 28/03 00:00Z; Paris changes time at 01:00Z.
    game = {"id": "d1", "debut": "2027-03-27T20:00", "domicile": "Heat", "exterieur": "Bulls"}
    project(tmp_path, monkeypatch, calendar=[game])
    (tmp_path / "reglages.json").write_text(json.dumps({
        "reveil": {d: "12:00" for d in ("lundi", "mardi", "mercredi", "jeudi", "vendredi",
                                         "samedi", "dimanche")},
        "sommeil_min_heures": 1}), encoding="utf-8")
    code, _, err = run(capsys, "--date", "2027-03-27", "--ics", "soiree.ics")
    assert code == 0, err
    lines = unfolded_lines(ics(tmp_path))
    assert "DTSTART:20270328T000000Z" in lines
    assert "DTEND:20270328T023000Z" in lines


@pytest.mark.parametrize("bad", ["\u2028", "\x85", "\x0b", "\x0c", "\x00", "\u2029", "\x1b"])
def test_control_and_unicode_line_breaks_never_reach_the_file(bad, tmp_path, monkeypatch, capsys):
    calendar = [{**CALENDAR[0], "id": f"x{bad}END:VEVENT", "domicile": f"Kni{bad}cks",
                 "diffusion": f"beIN{bad}Sports"}]
    project(tmp_path, monkeypatch, calendar=calendar)
    code, _, err = run(capsys, "--date", "2027-01-20", "--ics", "soiree.ics")
    assert code == 0, err
    content = ics(tmp_path)
    assert bad not in content
    lines = unfolded_lines(content)
    assert len(content.replace("\r\n ", "").splitlines()) == len(lines)
    assert lines.count("END:VEVENT") == 1
    assert "UID:x END:VEVENT@night-owl" in lines
    assert "SUMMARY:Celtics @ Kni cks" in lines


@pytest.mark.parametrize("name", ["a\x00b.ics", "\udcff.ics", "a\nb.ics", "a\u202eb.ics"])
def test_unprintable_ics_name_is_refused_without_echo(name, tmp_path, monkeypatch, capsys):
    project(tmp_path, monkeypatch)
    code, out, err = run(capsys, "--date", "2027-01-20", "--ics", name)
    assert code == 1
    assert err == "Erreur : fichier agenda invalide : nom illisible.\n"
    assert out == ""
    assert [p.name for p in tmp_path.iterdir()] == ["data"]
