"""Tests for night_owl.nba (ESPN download) and the `maj` command.

No test uses the network: a fake opener returns hand-written payloads that
mimic the structure of ESPN's public scoreboard. Ids, teams and scores are
fictional; 187 and 143 are unique scores used to detect any spoiler.
"""

import io
import json
import urllib.error
from datetime import date, datetime
from zoneinfo import ZoneInfo

import pytest

from night_owl.cli import main
from night_owl.nba import ESPN_URL, NbaError, load_broadcasts, parse_events, update
from night_owl.schedule import games_of_night, load_games

PARIS = ZoneInfo("Europe/Paris")
SPOILERS = ("187", "143")


def espn_event(event_id, when, home="Knicks", away="Celtics", status="STATUS_SCHEDULED",
               completed=False, period=0, home_score="0", away_score="0"):
    return {
        "id": event_id,
        "date": when,
        "status": {"period": period, "type": {"name": status, "completed": completed}},
        "competitions": [{
            "competitors": [
                {"homeAway": "home", "score": home_score, "team": {"shortDisplayName": home}},
                {"homeAway": "away", "score": away_score, "team": {"shortDisplayName": away}},
            ],
            "broadcasts": [{"names": ["US Network"]}],
        }],
    }


def payload(*events):
    return {"events": list(events)}


class FakeResponse(io.BytesIO):
    status = 200

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class FakeOpener:
    """Returns a payload per ESPN date (AAAAMMJJ); empty day otherwise."""

    def __init__(self, days=None, error=None, raw=None):
        self.days = days or {}
        self.error = error
        self.raw = raw
        self.urls = []

    def __call__(self, request, timeout=None):
        url = request.full_url if hasattr(request, "full_url") else request
        self.urls.append(url)
        if self.error:
            raise self.error
        if self.raw is not None:
            return FakeResponse(self.raw)
        day = url.rsplit("=", 1)[-1]
        return FakeResponse(json.dumps(self.days.get(day, payload())).encode())


FINAL_OT = espn_event("901", "2027-01-21T00:30Z", status="STATUS_FINAL", completed=True,
                      period=5, home_score="187", away_score="143")


def test_utc_start_is_converted_to_new_york_local_time():
    games, _ = parse_events(payload(espn_event("1", "2026-12-11T00:00Z")))
    assert games[0]["debut"] == "2026-12-10T19:00"
    assert games[0]["id"] == "espn-1"
    assert (games[0]["domicile"], games[0]["exterieur"]) == ("Knicks", "Celtics")


def test_us_broadcasters_are_ignored():
    games, _ = parse_events(payload(espn_event("1", "2026-12-11T00:00Z")))
    assert "diffusion" not in games[0]


def test_march_gap_end_to_end(tmp_path):
    # 23:30 UTC on 18/03/2027 = 19:30 in New York (EDT) = 00:30 in Paris (CET).
    opener = FakeOpener({"20270318": payload(espn_event("2", "2027-03-18T23:30Z"))})
    update(date(2027, 3, 18), 1, tmp_path, opener=opener)
    games = load_games(tmp_path / "calendrier.json")
    night = games_of_night(games, date(2027, 3, 18))
    assert night[0].start_paris == datetime(2027, 3, 19, 0, 30, tzinfo=PARIS)


def test_final_with_overtime_gives_result():
    _, results = parse_events(payload(FINAL_OT))
    assert results == [{"id": "espn-901", "points_domicile": 187, "points_exterieur": 143,
                        "prolongation": True}]


def test_final_in_regulation_has_no_overtime():
    event = espn_event("3", "2027-01-21T00:30Z", status="STATUS_FINAL", completed=True,
                       period=4, home_score="100", away_score="90")
    _, results = parse_events(payload(event))
    assert results[0]["prolongation"] is False


@pytest.mark.parametrize("status", ["STATUS_SCHEDULED", "STATUS_POSTPONED", "STATUS_IN_PROGRESS"])
def test_unfinished_games_have_no_result(status):
    games, results = parse_events(payload(espn_event("4", "2027-01-21T00:30Z", status=status)))
    assert len(games) == 1
    assert results == []


@pytest.mark.parametrize(
    "breaker",
    [
        lambda e: e.pop("date"),
        lambda e: e["competitions"][0]["competitors"].pop(),
        lambda e: e["competitions"][0]["competitors"][0]["team"].update(shortDisplayName=""),
        lambda e: e.update(date="demain"),
    ],
)
def test_unexpected_structure_is_a_clear_error(breaker):
    event = espn_event("5", "2027-01-21T00:30Z")
    breaker(event)
    with pytest.raises(NbaError, match="espn-5|structure"):
        parse_events(payload(event))


def test_bad_score_error_does_not_echo_the_value():
    event = espn_event("6", "2027-01-21T00:30Z", status="STATUS_FINAL", completed=True,
                       period=4, home_score="187x", away_score="143")
    with pytest.raises(NbaError) as error:
        parse_events(payload(event))
    assert not any(s in str(error.value) for s in SPOILERS)


def test_update_requests_d_minus_1_to_d_plus_6(tmp_path):
    # 7 days from D, plus D-1 for the morning brief: 8 requests.
    opener = FakeOpener()
    update(date(2027, 1, 20), 7, tmp_path, opener=opener)
    days = [url.rsplit("=", 1)[-1] for url in opener.urls]
    assert days == [f"202701{d}" for d in range(19, 27)]
    assert opener.urls[0] == ESPN_URL.format("20270119")


def test_update_writes_loadable_files(tmp_path):
    opener = FakeOpener({"20270120": payload(FINAL_OT, espn_event("7", "2027-01-21T03:00Z"))})
    summary = update(date(2027, 1, 20), 1, tmp_path, opener=opener)
    assert summary == {"journees": 2, "matchs": 2, "resultats": 1}
    games = load_games(tmp_path / "calendrier.json")
    assert [g.id for g in games] == ["espn-901", "espn-7"]
    results = json.loads((tmp_path / "resultats.json").read_text(encoding="utf-8"))
    assert results[0]["id"] == "espn-901"


def test_broadcasts_file_match_beats_team(tmp_path):
    (tmp_path / "diffusion.json").write_text(json.dumps(
        {"equipes": {"Knicks": "Chaine A"}, "matchs": {"espn-7": "Chaine B"}}), encoding="utf-8")
    opener = FakeOpener({"20270120": payload(
        espn_event("7", "2027-01-21T03:00Z"),
        espn_event("8", "2027-01-21T04:00Z"),
        espn_event("9", "2027-01-21T05:00Z", home="Heat", away="Bulls"),
    )})
    update(date(2027, 1, 20), 1, tmp_path, opener=opener)
    labels = {g.id: g.broadcaster_label for g in load_games(tmp_path / "calendrier.json")}
    assert labels == {"espn-7": "Chaine B", "espn-8": "Chaine A", "espn-9": "diffuseur inconnu"}


def test_missing_broadcasts_file_is_empty(tmp_path):
    assert load_broadcasts(tmp_path / "diffusion.json") == {"equipes": {}, "matchs": {}}


@pytest.mark.parametrize("content", ["[1", '["x"]', '{"equipes": {"Knicks": 5}}'])
def test_invalid_broadcasts_file_is_a_clear_error(content, tmp_path):
    path = tmp_path / "diffusion.json"
    path.write_text(content, encoding="utf-8")
    with pytest.raises(NbaError, match="diffusion.json"):
        load_broadcasts(path)


# --- `maj` command -------------------------------------------------------

NOW = datetime(2027, 1, 20, 12, 0, tzinfo=PARIS)


def run_maj(tmp_path, monkeypatch, capsys, opener, *args):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "data").mkdir(exist_ok=True)
    code = main(["maj", *args], now=NOW, opener=opener)
    out = capsys.readouterr()
    return code, out.out, out.err


def test_maj_prints_summary_without_any_score(tmp_path, monkeypatch, capsys):
    opener = FakeOpener({"20270120": payload(FINAL_OT)})
    code, out, err = run_maj(tmp_path, monkeypatch, capsys, opener, "--jours", "1")
    assert code == 0, err
    assert "2 journées récupérées : 1 matchs, 1 résultats enregistrés (scores cachés)." in out
    assert not any(s in out + err for s in SPOILERS)


@pytest.mark.parametrize(
    "opener",
    [
        FakeOpener(error=urllib.error.URLError("no route")),
        FakeOpener(error=urllib.error.HTTPError(ESPN_URL, 503, "busy", {}, None)),
        FakeOpener(error=TimeoutError("timed out")),
        FakeOpener(raw=b"<html>not json</html>"),
        FakeOpener(raw=json.dumps({"events": [{"id": "1"}]}).encode()),
    ],
)
def test_maj_errors_keep_old_files(opener, tmp_path, monkeypatch, capsys):
    data = tmp_path / "data"
    data.mkdir()
    (data / "calendrier.json").write_text("ancien calendrier", encoding="utf-8")
    (data / "resultats.json").write_text("anciens résultats", encoding="utf-8")
    code, out, err = run_maj(tmp_path, monkeypatch, capsys, opener)
    assert code == 1
    # The message must come from the download, not from argparse refusing `maj`.
    assert err.startswith("Erreur : ESPN")
    assert "Traceback" not in err
    assert (data / "calendrier.json").read_text(encoding="utf-8") == "ancien calendrier"
    assert (data / "resultats.json").read_text(encoding="utf-8") == "anciens résultats"


@pytest.mark.parametrize("value", ["0", "32", "abc"])
def test_maj_rejects_bad_day_count(value, tmp_path, monkeypatch, capsys):
    code, _, err = run_maj(tmp_path, monkeypatch, capsys, FakeOpener(), "--jours", value)
    assert code == 1
    assert "nombre de jours invalide" in err


def test_maj_then_ce_soir_shows_real_games(tmp_path, monkeypatch, capsys):
    opener = FakeOpener({"20270120": payload(espn_event("7", "2027-01-21T00:30Z"))})
    run_maj(tmp_path, monkeypatch, capsys, opener, "--jours", "1")
    assert main(["ce-soir", "--date", "2027-01-20"], now=NOW) == 0
    assert "jeu. 21/01 01:30  Celtics @ Knicks - diffuseur inconnu" in capsys.readouterr().out
