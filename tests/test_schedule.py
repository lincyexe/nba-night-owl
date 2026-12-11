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
    with pytest.raises(ScheduleError, match=f'clé "{key}" manquante'):
        load_games(write_calendar(tmp_path, [entry]))


@pytest.mark.parametrize(
    "debut",
    [
        "2027-01-20 19:30",
        "2027-01-20T19:30-05:00",
        "20/01/2027 19:30",
        "2027-02-30T19:30",
        "2027-1-20T9:30",  # strptime alone would accept it
        123,
    ],
)
def test_bad_start_format_is_a_clear_error(debut, tmp_path):
    with pytest.raises(ScheduleError, match=r'match m1, "debut" doit être au format'):
        load_games(write_calendar(tmp_path, [game(debut=debut)]))


@pytest.mark.parametrize("debut", ["9999-12-31T23:59", "9999-12-31T18:00"])
def test_start_at_end_of_time_is_a_clear_error(debut, tmp_path):
    # 18:00 survives the UTC round trip but overflows once converted to Paris.
    with pytest.raises(ScheduleError, match="m1"):
        load_games(write_calendar(tmp_path, [game(debut=debut)]))


def test_deeply_nested_json_is_a_clear_error(tmp_path):
    path = tmp_path / "calendrier.json"
    path.write_text("[" * 100000 + "]" * 100000, encoding="utf-8")
    with pytest.raises(ScheduleError, match="JSON invalide"):
        load_games(path)


def test_start_in_new_york_dst_gap_is_rejected(tmp_path):
    # 02:30 does not exist in New York on 14/03/2027 (clocks jump to 03:00).
    with pytest.raises(ScheduleError, match="n'existe pas à New York"):
        load_games(write_calendar(tmp_path, [game(debut="2027-03-14T02:30")]))


@pytest.mark.parametrize(
    "field, value",
    [("id", ""), ("id", 7), ("domicile", None), ("domicile", "  "), ("exterieur", {"x": 1})],
)
def test_text_fields_must_be_non_empty_strings(field, value, tmp_path):
    entry = game()
    entry[field] = value
    with pytest.raises(ScheduleError, match=f'"{field}" doit être un texte non vide'):
        load_games(write_calendar(tmp_path, [entry]))


@pytest.mark.parametrize("value", [["a"], 5, {"x": 1}])
def test_broadcaster_must_be_text_or_null(value, tmp_path):
    with pytest.raises(ScheduleError, match='"diffusion" doit être un texte'):
        load_games(write_calendar(tmp_path, [game(diffusion=value)]))


def test_null_broadcaster_is_unknown(tmp_path):
    assert load_one(tmp_path, diffusion=None).broadcaster_label == "diffuseur inconnu"


def test_duplicate_id_is_an_error(tmp_path):
    path = write_calendar(tmp_path, [game("m1"), game("m1", debut="2027-01-21T19:30")])
    with pytest.raises(ScheduleError, match='id "m1" en double'):
        load_games(path)


def test_error_message_names_the_file(tmp_path):
    path = write_calendar(tmp_path, [game(debut="nope")])
    with pytest.raises(ScheduleError, match="calendrier.json"):
        load_games(path)


@pytest.mark.parametrize("debut", ["2027-01-20T19:30\n", "٢٠٢٧-01-20T19:30"])
def test_start_rejects_trailing_newline_and_non_latin_digits(debut, tmp_path):
    with pytest.raises(ScheduleError, match='"debut" doit être au format'):
        load_games(write_calendar(tmp_path, [game(debut=debut)]))


def test_integer_too_long_for_json_is_a_clear_error(tmp_path):
    # Python refuses to parse integers over 4300 digits (ValueError, not JSONDecodeError).
    path = tmp_path / "calendrier.json"
    path.write_text("[" + "1" * 5000 + "]", encoding="utf-8")
    with pytest.raises(ScheduleError, match="JSON invalide"):
        load_games(path)
