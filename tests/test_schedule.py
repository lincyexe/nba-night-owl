"""Tests for night_owl.schedule: loading the calendar and Paris-time nights."""

import json
from datetime import date, datetime
from zoneinfo import ZoneInfo

import pytest

from night_owl.schedule import ScheduleError, games_of_night, load_games, night_window

PARIS = ZoneInfo("Europe/Paris")


def write_calendar(tmp_path, games):
    path = tmp_path / "calendrier.json"
    path.write_text(json.dumps(games), encoding="utf-8")
    return path


def game(game_id="m1", debut="2027-01-20T19:30", **extra):
    entry = {"id": game_id, "debut": debut, "domicile": "Knicks", "exterieur": "Celtics"}
    entry.update(extra)
    return entry


def load_one(tmp_path, **kwargs):
    return load_games(write_calendar(tmp_path, [game(**kwargs)]))[0]


def test_march_dst_gap_is_five_hours(tmp_path):
    # US switched to summer time on 14/03/2027, Europe only on 28/03/2027.
    start = load_one(tmp_path, debut="2027-03-17T19:30").start_paris
    assert start == datetime(2027, 3, 18, 0, 30, tzinfo=PARIS)


def test_winter_gap_is_six_hours(tmp_path):
    start = load_one(tmp_path, debut="2027-01-20T19:30").start_paris
    assert start == datetime(2027, 1, 21, 1, 30, tzinfo=PARIS)


def test_game_after_midnight_belongs_to_previous_night(tmp_path):
    games = load_games(write_calendar(tmp_path, [game(debut="2027-01-20T19:30")]))
    assert [g.id for g in games_of_night(games, date(2027, 1, 20))] == ["m1"]
    assert games_of_night(games, date(2027, 1, 21)) == []


def test_night_window_bounds():
    start, end = night_window(date(2027, 1, 20))
    assert start == datetime(2027, 1, 20, 18, 0, tzinfo=PARIS)
    assert end == datetime(2027, 1, 21, 12, 0, tzinfo=PARIS)


def test_night_start_is_inclusive_and_end_exclusive(tmp_path):
    games = load_games(
        write_calendar(
            tmp_path,
            [
                game("start", debut="2027-01-20T12:00"),  # 18:00 Paris on 20/01
                game("end", debut="2027-01-21T06:00"),  # 12:00 Paris on 21/01
            ],
        )
    )
    assert [g.id for g in games_of_night(games, date(2027, 1, 20))] == ["start"]


def test_games_are_sorted_by_start(tmp_path):
    games = load_games(
        write_calendar(
            tmp_path,
            [game("late", debut="2027-01-20T22:30"), game("early", debut="2027-01-20T19:00")],
        )
    )
    assert [g.id for g in games_of_night(games, date(2027, 1, 20))] == ["early", "late"]


def test_broadcaster_is_read_from_file(tmp_path):
    assert load_one(tmp_path, diffusion="beIN Sports 1").broadcaster_label == "beIN Sports 1"


@pytest.mark.parametrize("extra", [{}, {"diffusion": ""}, {"diffusion": "   "}])
def test_missing_or_empty_broadcaster_is_unknown(extra, tmp_path):
    assert load_one(tmp_path, **extra).broadcaster_label == "diffuseur inconnu"


def test_missing_file_is_a_clear_error(tmp_path):
    with pytest.raises(ScheduleError, match="introuvable"):
        load_games(tmp_path / "absent.json")


def test_invalid_json_is_a_clear_error(tmp_path):
    path = tmp_path / "calendrier.json"
    path.write_text("[{", encoding="utf-8")
    with pytest.raises(ScheduleError, match="JSON invalide"):
        load_games(path)


def test_calendar_must_be_a_list(tmp_path):
    path = write_calendar(tmp_path, {"id": "m1"})
    with pytest.raises(ScheduleError, match="liste"):
        load_games(path)


@pytest.mark.parametrize("key", ["id", "debut", "domicile", "exterieur"])
def test_missing_key_is_a_clear_error(key, tmp_path):
    entry = game()
    del entry[key]
    with pytest.raises(ScheduleError, match=key):
        load_games(write_calendar(tmp_path, [entry]))


@pytest.mark.parametrize("debut", ["2027-01-20 19:30", "2027-01-20T19:30-05:00", "20/01/2027 19:30", "2027-02-30T19:30"])
def test_bad_start_format_is_a_clear_error(debut, tmp_path):
    with pytest.raises(ScheduleError, match="m1"):
        load_games(write_calendar(tmp_path, [game(debut=debut)]))


def test_error_message_names_the_file(tmp_path):
    path = write_calendar(tmp_path, [game(debut="nope")])
    with pytest.raises(ScheduleError, match="calendrier.json"):
        load_games(path)
