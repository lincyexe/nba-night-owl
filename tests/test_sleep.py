"""Tests for night_owl.sleep: sleep rule, wake-up time, and settings."""

import json
from datetime import datetime, time
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from night_owl.schedule import NEW_YORK, PARIS, Game
from night_owl.sleep import (
    SleepError,
    applicable_wake_up,
    default_settings,
    estimated_end,
    load_settings,
    parse_sleep_hours,
    parse_wake_time,
    parse_weekday,
    save_settings,
    verdict,
)

ROOT = Path(__file__).resolve().parent.parent


def make_game_paris(paris_dt: datetime, game_id: str = "m1") -> Game:
    return Game(
        id=game_id,
        start=paris_dt.astimezone(NEW_YORK),
        home="Knicks",
        away="Celtics",
        broadcaster="NBA League Pass",
    )


def custom_settings(wake_times=None, min_sleep_hours=7):
    base = default_settings()
    merged = dict(base.wake_times)
    if wake_times:
        merged.update(wake_times)
    return type(base)(wake_times=merged, min_sleep_hours=min_sleep_hours)


def test_default_settings_values():
    settings = default_settings()
    assert settings.min_sleep_hours == 7
    for day in ("lundi", "mardi", "mercredi", "jeudi", "vendredi"):
        assert settings.wake_times[day] == time(7, 30)
    for day in ("samedi", "dimanche"):
        assert settings.wake_times[day] == time(9, 0)


def test_monday_2100_paris_end_2330_tuesday_0730_is_live():
    # Monday 2027-01-18 21:00 Paris -> end 23:30 -> Tuesday 07:30 wake-up = 8h >= 7h
    game = make_game_paris(datetime(2027, 1, 18, 21, 0, tzinfo=PARIS))
    settings = default_settings()
    assert estimated_end(game.start) == datetime(2027, 1, 18, 23, 30, tzinfo=PARIS)
    assert applicable_wake_up(estimated_end(game.start), settings) == datetime(
        2027, 1, 19, 7, 30, tzinfo=PARIS
    )
    assert verdict(game, settings) == "en direct"


def test_tuesday_0130_paris_end_0400_tuesday_0800_is_replay():
    # Tuesday 2027-01-19 01:30 Paris -> end 04:00 -> Tuesday 08:00 wake-up = 4h < 7h
    game = make_game_paris(datetime(2027, 1, 19, 1, 30, tzinfo=PARIS))
    settings = custom_settings({"mardi": time(8, 0)}, min_sleep_hours=7)
    assert estimated_end(game.start) == datetime(2027, 1, 19, 4, 0, tzinfo=PARIS)
    assert applicable_wake_up(estimated_end(game.start), settings) == datetime(
        2027, 1, 19, 8, 0, tzinfo=PARIS
    )
    assert verdict(game, settings) == "replay"


def test_exactly_7h_before_wakeup_is_live():
    # Monday 2027-01-18 22:00 Paris -> end Tuesday 00:30 -> Tuesday 07:30 wake-up = 7h00
    game = make_game_paris(datetime(2027, 1, 18, 22, 0, tzinfo=PARIS))
    assert verdict(game, default_settings()) == "en direct"


def test_one_minute_less_than_min_sleep_is_replay():
    # Monday 2027-01-18 22:01 Paris -> end Tuesday 00:31 -> Tuesday 07:30 wake-up = 6h59
    game = make_game_paris(datetime(2027, 1, 18, 22, 1, tzinfo=PARIS))
    assert verdict(game, default_settings()) == "replay"


def test_applicable_wakeup_is_strictly_after_estimated_end():
    # End Tuesday 07:30, Tuesday wake-up 07:30 -> must pick Wednesday 07:30
    game = make_game_paris(datetime(2027, 1, 19, 5, 0, tzinfo=PARIS))
    settings = default_settings()
    assert applicable_wake_up(estimated_end(game.start), settings) == datetime(
        2027, 1, 20, 7, 30, tzinfo=PARIS
    )
    assert verdict(game, settings) == "en direct"


def test_decimal_min_sleep_hours():
    # End Tuesday 00:30 -> Tuesday 07:30 wake-up = 7h00 < 7.5h
    game = make_game_paris(datetime(2027, 1, 18, 22, 0, tzinfo=PARIS))
    assert verdict(game, custom_settings(min_sleep_hours=7.5)) == "replay"
    # End Tuesday 00:00 -> Tuesday 07:30 wake-up = 7h30 >= 7.5h
    earlier = make_game_paris(datetime(2027, 1, 18, 21, 30, tzinfo=PARIS))
    assert verdict(earlier, custom_settings(min_sleep_hours=7.5)) == "en direct"


def test_paris_spring_dst_uses_real_elapsed_time():
    # 2027-03-28: Paris jumps 02:00 -> 03:00.
    # Start 00:30+01:00 (23:30 UTC Mar 27) + 2h30 elapsed = 02:00 UTC = 04:00+02:00 Paris.
    # Wake-up Sunday 10:30+02:00 = 08:30 UTC -> 6h30 real sleep (< 7h -> replay).
    game = make_game_paris(datetime(2027, 3, 28, 0, 30, tzinfo=PARIS))
    settings = custom_settings({"dimanche": time(10, 30)}, min_sleep_hours=7)
    end = estimated_end(game.start)
    assert end.astimezone(ZoneInfo("UTC")) == datetime(2027, 3, 28, 2, 0, tzinfo=ZoneInfo("UTC"))
    assert end == datetime(2027, 3, 28, 4, 0, tzinfo=PARIS)
    assert verdict(game, settings) == "replay"


def test_paris_fall_dst_uses_real_elapsed_time():
    # 2027-10-31: Paris falls back 03:00+02:00 -> 02:00+01:00.
    # Start 2027-10-30 23:00+02:00 (21:00 UTC) + 2h30 = 23:30 UTC = 2027-10-31 01:30+02:00.
    # Wake-up Sunday 07:30+01:00 (06:30 UTC) -> 7h00 real sleep (>= 7h -> en direct).
    game = make_game_paris(datetime(2027, 10, 30, 23, 0, tzinfo=PARIS))
    settings = custom_settings({"dimanche": time(7, 30)}, min_sleep_hours=7)
    assert verdict(game, settings) == "en direct"


def test_paris_spring_dst_skipped_wakeup_time_moves_to_next_valid_day():
    # 2027-03-28 02:30 does not exist in Paris; if Sunday wake-up is 02:30,
    # an end at 01:00+01:00 must find Monday 02:30+02:00.
    end = datetime(2027, 3, 28, 1, 0, tzinfo=PARIS)
    settings = custom_settings({"dimanche": time(2, 30), "lundi": time(2, 30)})
    assert applicable_wake_up(end, settings) == datetime(2027, 3, 29, 2, 30, tzinfo=PARIS)


def test_paris_fall_dst_repeated_wakeup_time_picks_second_occurrence():
    # 2027-10-31 02:30 happens twice: fold=0 (+02:00) and fold=1 (+01:00).
    # If end is 02:45+02:00 (fold=0, 00:45 UTC), next 02:30 is fold=1 (+01:00, 01:30 UTC).
    end = datetime(2027, 10, 31, 2, 45, tzinfo=PARIS, fold=0)
    settings = custom_settings({"dimanche": time(2, 30)})
    wake = applicable_wake_up(end, settings)
    assert wake.astimezone(ZoneInfo("UTC")) == datetime(2027, 10, 31, 1, 30, tzinfo=ZoneInfo("UTC"))
    assert wake.fold == 1


def test_missing_settings_file_returns_defaults_and_flag(tmp_path):
    settings, used_defaults = load_settings(tmp_path / "reglages.json")
    assert used_defaults is True
    assert settings == default_settings()


def test_save_and_load_settings_round_trip(tmp_path):
    path = tmp_path / "reglages.json"
    settings = custom_settings({"lundi": time(6, 45)}, min_sleep_hours=8.5)
    save_settings(path, settings)
    loaded, used_defaults = load_settings(path)
    assert used_defaults is False
    assert loaded == settings


def test_reglages_example_matches_defaults():
    example = ROOT / "reglages.example.json"
    assert example.exists()
    loaded, used_defaults = load_settings(example)
    assert used_defaults is False
    assert loaded == default_settings()


def test_invalid_json_in_settings_is_a_clear_error(tmp_path):
    path = tmp_path / "reglages.json"
    path.write_text("{", encoding="utf-8")
    with pytest.raises(SleepError, match="JSON invalide"):
        load_settings(path)


def test_settings_must_be_an_object(tmp_path):
    path = tmp_path / "reglages.json"
    path.write_text("[]", encoding="utf-8")
    with pytest.raises(SleepError, match="objet JSON"):
        load_settings(path)


def test_settings_missing_weekday_is_an_error(tmp_path):
    path = tmp_path / "reglages.json"
    data = {
        "reveil": {
            "lundi": "07:30",
            "mardi": "07:30",
            "mercredi": "07:30",
            "jeudi": "07:30",
            "vendredi": "07:30",
            "samedi": "09:00",
        },
        "sommeil_min_heures": 7,
    }
    path.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(SleepError, match="dimanche"):
        load_settings(path)


def test_settings_unknown_weekday_is_an_error(tmp_path):
    path = tmp_path / "reglages.json"
    data = {
        "reveil": {
            "lundii": "07:30",
            "mardi": "07:30",
            "mercredi": "07:30",
            "jeudi": "07:30",
            "vendredi": "07:30",
            "samedi": "09:00",
            "dimanche": "09:00",
        },
        "sommeil_min_heures": 7,
    }
    path.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(SleepError, match="inconnu"):
        load_settings(path)


@pytest.mark.parametrize("bad_sleep", [0, -1, 25, True, "7", None])
def test_settings_invalid_min_sleep_is_an_error(bad_sleep, tmp_path):
    path = tmp_path / "reglages.json"
    data = {
        "reveil": {
            "lundi": "07:30",
            "mardi": "07:30",
            "mercredi": "07:30",
            "jeudi": "07:30",
            "vendredi": "07:30",
            "samedi": "09:00",
            "dimanche": "09:00",
        },
        "sommeil_min_heures": bad_sleep,
    }
    path.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(SleepError, match="sommeil_min_heures"):
        load_settings(path)


def test_settings_nan_min_sleep_is_an_error(tmp_path):
    path = tmp_path / "reglages.json"
    raw = (
        '{"reveil": {"lundi": "07:30", "mardi": "07:30", "mercredi": "07:30", '
        '"jeudi": "07:30", "vendredi": "07:30", "samedi": "09:00", "dimanche": "09:00"}, '
        '"sommeil_min_heures": NaN}'
    )
    path.write_text(raw, encoding="utf-8")
    with pytest.raises(SleepError, match="sommeil_min_heures"):
        load_settings(path)


@pytest.mark.parametrize("day", ["lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche"])
def test_parse_valid_weekday(day):
    assert parse_weekday(day) == day


@pytest.mark.parametrize("bad", ["lundii", "Lundi", "monday", "", "  "])
def test_parse_invalid_weekday(bad):
    with pytest.raises(SleepError, match="jour inconnu"):
        parse_weekday(bad)


@pytest.mark.parametrize("raw, expected", [("00:00", time(0, 0)), ("07:30", time(7, 30)), ("23:59", time(23, 59))])
def test_parse_valid_wake_time(raw, expected):
    assert parse_wake_time(raw) == expected


@pytest.mark.parametrize("bad", ["7:30", "24:00", "07:60", "07:30:00", "07h30", "abc", ""])
def test_parse_invalid_wake_time(bad):
    with pytest.raises(SleepError, match="heure de réveil invalide"):
        parse_wake_time(bad)


@pytest.mark.parametrize("raw, expected", [("7", 7), ("7.5", 7.5), ("1", 1), ("24", 24)])
def test_parse_valid_sleep_hours(raw, expected):
    assert parse_sleep_hours(raw) == expected


@pytest.mark.parametrize("bad", ["0", "-1", "-1.5", "24.5", "25", "abc", "7,5", "7h30", "1_0", "nan", "inf", ""])
def test_parse_invalid_sleep_hours(bad):
    with pytest.raises(SleepError, match="durée de sommeil invalide"):
        parse_sleep_hours(bad)


def test_settings_missing_top_level_key_is_an_error(tmp_path):
    path = tmp_path / "reglages.json"
    path.write_text('{"sommeil_min_heures": 7}', encoding="utf-8")
    with pytest.raises(SleepError, match='clé "reveil" manquante'):
        load_settings(path)


def test_settings_reveil_must_be_an_object(tmp_path):
    path = tmp_path / "reglages.json"
    path.write_text('{"reveil": [], "sommeil_min_heures": 7}', encoding="utf-8")
    with pytest.raises(SleepError, match='"reveil" doit être un objet JSON'):
        load_settings(path)


@pytest.mark.parametrize("bad_time", ["7:30", "24:00", 730])
def test_settings_invalid_wake_time_in_file_is_an_error(bad_time, tmp_path):
    path = tmp_path / "reglages.json"
    data = {
        "reveil": {
            "lundi": bad_time,
            "mardi": "07:30",
            "mercredi": "07:30",
            "jeudi": "07:30",
            "vendredi": "07:30",
            "samedi": "09:00",
            "dimanche": "09:00",
        },
        "sommeil_min_heures": 7,
    }
    path.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(SleepError, match="réveil du lundi"):
        load_settings(path)


# Relecteur review of PR #4 (11/12): validation gaps.
@pytest.mark.parametrize("text", ["07:30\n", "٠٧:٣٠", "07:30 "])
def test_wake_time_rejects_trailing_newline_and_non_latin_digits(text):
    with pytest.raises(SleepError, match="heure de réveil invalide"):
        parse_wake_time(text)


@pytest.mark.parametrize("text", ["7\n", "٧", "7.5\n"])
def test_sleep_hours_rejects_trailing_newline_and_non_latin_digits(text):
    with pytest.raises(SleepError, match="durée de sommeil invalide"):
        parse_sleep_hours(text)


def test_huge_min_sleep_in_file_is_a_clear_error(tmp_path):
    path = tmp_path / "reglages.json"
    reveil = {d: "07:30" for d in ["lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche"]}
    path.write_text('{"reveil": %s, "sommeil_min_heures": 1%s}' % (json.dumps(reveil), "0" * 400), encoding="utf-8")
    with pytest.raises(SleepError, match="sommeil_min_heures"):
        load_settings(path)


def test_integer_too_long_in_settings_is_a_clear_error(tmp_path):
    path = tmp_path / "reglages.json"
    path.write_text('{"sommeil_min_heures": ' + "1" * 5000 + "}", encoding="utf-8")
    with pytest.raises(SleepError, match="JSON invalide"):
        load_settings(path)
