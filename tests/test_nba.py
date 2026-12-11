"""Tests for night_owl.nba (ESPN download) and the `maj` command.

No test uses the network: a fake opener returns hand-written payloads that
mimic the structure of ESPN's public scoreboard. Ids, teams and scores are
fictional; 187 and 143 are unique scores used to detect any spoiler.
"""

import io
import json
import urllib.error
import urllib.request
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
    assert err == f'Erreur : nombre de jours invalide "{value}", attendu un entier de 1 à 31.\n'


def test_maj_then_ce_soir_shows_real_games(tmp_path, monkeypatch, capsys):
    opener = FakeOpener({"20270120": payload(espn_event("7", "2027-01-21T00:30Z"))})
    run_maj(tmp_path, monkeypatch, capsys, opener, "--jours", "1")
    assert main(["ce-soir", "--date", "2027-01-20"], now=NOW) == 0
    assert "jeu. 21/01 01:30  Celtics @ Knicks - diffuseur inconnu" in capsys.readouterr().out


# --- Review fixes (relecteur + Gemini) -------------------------------------

import http.client
import os

from night_owl import nba


class FailingDayOpener(FakeOpener):
    """Succeeds for every day except `failing_day` (AAAAMMJJ)."""

    def __init__(self, days, failing_day):
        super().__init__(days)
        self.failing_day = failing_day

    def __call__(self, request, timeout=None):
        if request.full_url.endswith(self.failing_day):
            raise urllib.error.URLError("no route")
        return super().__call__(request, timeout)


def old_files(tmp_path):
    data = tmp_path / "data"
    data.mkdir(exist_ok=True)
    (data / "calendrier.json").write_text("ancien calendrier", encoding="utf-8")
    (data / "resultats.json").write_text("anciens résultats", encoding="utf-8")
    return data


def assert_old_files_kept(data):
    assert (data / "calendrier.json").read_text(encoding="utf-8") == "ancien calendrier"
    assert (data / "resultats.json").read_text(encoding="utf-8") == "anciens résultats"
    assert sorted(p.name for p in data.iterdir()) == ["calendrier.json", "resultats.json"]


def test_failure_on_a_later_day_keeps_old_files(tmp_path, monkeypatch, capsys):
    data = old_files(tmp_path)
    opener = FailingDayOpener({"20270120": payload(FINAL_OT)}, failing_day="20270122")
    code, _, err = run_maj(tmp_path, monkeypatch, capsys, opener, "--date", "2027-01-20", "--jours", "3")
    assert code == 1
    assert err == "Erreur : ESPN (22/01/2027) : impossible de joindre le serveur (pas de connexion ?).\n"
    assert_old_files_kept(data)


def test_second_write_failure_restores_first_file(tmp_path, monkeypatch, capsys):
    data = old_files(tmp_path)
    real_replace = os.replace

    def flaky_replace(src, dst):
        if str(dst).endswith("resultats.json"):
            raise PermissionError("denied")
        return real_replace(src, dst)

    monkeypatch.setattr(nba.os, "replace", flaky_replace)
    code, _, err = run_maj(tmp_path, monkeypatch, capsys, FakeOpener({"20270120": payload(FINAL_OT)}),
                           "--date", "2027-01-20", "--jours", "1")
    assert code == 1
    assert err == "Erreur : data : écriture impossible, anciens fichiers conservés.\n"
    assert_old_files_kept(data)


def test_results_path_is_a_directory_is_a_clear_error(tmp_path, monkeypatch, capsys):
    data = tmp_path / "data"
    data.mkdir()
    (data / "calendrier.json").write_text("ancien calendrier", encoding="utf-8")
    (data / "resultats.json").mkdir()
    code, _, err = run_maj(tmp_path, monkeypatch, capsys, FakeOpener({"20270120": payload(FINAL_OT)}),
                           "--date", "2027-01-20", "--jours", "1")
    assert code == 1
    assert err == "Erreur : data : écriture impossible, anciens fichiers conservés.\n"
    assert (data / "calendrier.json").read_text(encoding="utf-8") == "ancien calendrier"
    assert sorted(p.name for p in data.iterdir()) == ["calendrier.json", "resultats.json"]


def test_written_files_are_readable_by_others(tmp_path):
    update(date(2027, 1, 20), 1, tmp_path, opener=FakeOpener({"20270120": payload(FINAL_OT)}))
    assert (tmp_path / "calendrier.json").stat().st_mode & 0o777 == 0o644


@pytest.mark.parametrize("args", [["--date", "0001-01-01"], ["--date", "9999-12-30", "--jours", "5"]])
def test_maj_dates_out_of_range_are_a_clear_error(args, tmp_path, monkeypatch, capsys):
    code, _, err = run_maj(tmp_path, monkeypatch, capsys, FakeOpener(), *args)
    assert code == 1
    assert err == "Erreur : dates hors limites pour maj.\n"


@pytest.mark.parametrize(
    "when",
    ["0001-01-01T00:00Z", "9999-12-31T23:59-12:00"],
)
def test_extreme_espn_dates_are_a_clear_error(when):
    with pytest.raises(NbaError, match=r"^ESPN : structure inattendue pour le match espn-1 \(date\)\.$"):
        parse_events(payload(espn_event("1", when)))


def test_ambiguous_new_york_time_is_refused():
    # 2026-11-01 01:30 happens twice in New York (end of US summer time).
    with pytest.raises(NbaError, match=r"^ESPN : structure inattendue pour le match espn-1 \(heure ambiguë à New York\)\.$"):
        parse_events(payload(espn_event("1", "2026-11-01T06:30Z")))


def test_team_that_is_not_an_object_is_a_clear_error():
    event = espn_event("1", "2027-01-21T00:30Z")
    event["competitions"][0]["competitors"][0]["team"] = "Knicks"
    with pytest.raises(NbaError, match=r"^ESPN : structure inattendue pour le match espn-1 \(nom de l'équipe home\)\.$"):
        parse_events(payload(event))


@pytest.mark.parametrize("bad_id", [" 9 ", "", "9\n", "٩", "1" * 21, "../x"])
def test_ids_must_be_ascii_digits(bad_id):
    with pytest.raises(NbaError, match=r"^ESPN : structure inattendue \(id de match invalide\)\.$"):
        parse_events(payload(espn_event(bad_id, "2027-01-21T00:30Z")))


@pytest.mark.parametrize(
    "error",
    [http.client.IncompleteRead(b"partial"), http.client.BadStatusLine("x"), http.client.RemoteDisconnected("x")],
)
def test_http_protocol_errors_are_clear(error, tmp_path, monkeypatch, capsys):
    data = old_files(tmp_path)
    code, _, err = run_maj(tmp_path, monkeypatch, capsys, FakeOpener(error=error), "--date", "2027-01-20")
    assert code == 1
    assert err == "Erreur : ESPN (19/01/2027) : délai dépassé ou erreur réseau.\n"
    assert_old_files_kept(data)


def test_oversized_response_is_refused():
    big = b'{"events": []' + b" " * nba.MAX_BYTES + b"}"
    with pytest.raises(NbaError, match=r"^ESPN \(20/01/2027\) : réponse trop volumineuse\.$"):
        nba.fetch_day(date(2027, 1, 20), FakeOpener(raw=big))


@pytest.mark.parametrize(
    "target",
    ["http://site.api.espn.com/x", "https://evil.example/x", "https://127.0.0.1/x", "file:///etc/passwd"],
)
def test_redirects_outside_espn_are_refused(target):
    handler = nba.EspnOnlyRedirectHandler()
    request = urllib.request.Request(ESPN_URL.format("20270120"))
    with pytest.raises(urllib.error.HTTPError):
        handler.redirect_request(request, None, 302, "Found", {}, target)


def test_redirect_inside_espn_is_allowed():
    handler = nba.EspnOnlyRedirectHandler()
    request = urllib.request.Request(ESPN_URL.format("20270120"))
    assert handler.redirect_request(request, None, 302, "Found", {}, "https://site.api.espn.com/y") is not None


@pytest.mark.parametrize("status", ["STATUS_CANCELED", "STATUS_POSTPONED", "STATUS_FORFEIT", "STATUS_SUSPENDED"])
def test_cancelled_games_marked_completed_have_no_result(status):
    event = espn_event("1", "2027-01-21T00:30Z", status=status, completed=True, period=4,
                       home_score="187", away_score="143")
    games, results = parse_events(payload(event))
    assert len(games) == 1 and results == []


def test_no_score_in_calendar_file_or_on_bad_away_score(tmp_path, monkeypatch, capsys):
    run_maj(tmp_path, monkeypatch, capsys, FakeOpener({"20270120": payload(FINAL_OT)}),
            "--date", "2027-01-20", "--jours", "1")
    calendar = (tmp_path / "data" / "calendrier.json").read_text(encoding="utf-8")
    assert not any(s in calendar for s in SPOILERS)
    bad = espn_event("2", "2027-01-21T00:30Z", status="STATUS_FINAL", completed=True, period=4,
                     home_score="187", away_score="143x")
    code, out, err = run_maj(tmp_path, monkeypatch, capsys, FakeOpener({"20270120": payload(bad)}),
                             "--date", "2027-01-20", "--jours", "1")
    assert code == 1
    assert err == "Erreur : ESPN : structure inattendue pour le match espn-2 (score illisible).\n"
    assert not any(s in out + err for s in SPOILERS)


def test_update_uses_the_espn_only_opener_by_default(tmp_path, monkeypatch):
    class Recorder:
        def __init__(self):
            self.open = FakeOpener({"20270120": payload(FINAL_OT)})

    recorder = Recorder()
    monkeypatch.setattr(nba, "_ESPN_OPENER", recorder)
    update(date(2027, 1, 20), 1, tmp_path)
    assert len(recorder.open.urls) == 2


def test_default_opener_filters_redirects():
    assert any(isinstance(h, nba.EspnOnlyRedirectHandler) for h in nba._ESPN_OPENER.handlers)


def test_failed_restore_says_files_are_inconsistent(tmp_path, monkeypatch, capsys):
    data = old_files(tmp_path)
    real_replace = os.replace

    def flaky_replace(src, dst):
        if str(dst).endswith("resultats.json"):
            raise PermissionError("denied")
        return real_replace(src, dst)

    def full_disk(path, content):
        raise OSError("no space left")

    monkeypatch.setattr(nba.os, "replace", flaky_replace)
    monkeypatch.setattr(nba, "_write_temp_bytes", full_disk)
    code, _, err = run_maj(tmp_path, monkeypatch, capsys, FakeOpener({"20270120": payload(FINAL_OT)}),
                           "--date", "2027-01-20", "--jours", "1")
    assert code == 1
    assert err == "Erreur : data : écriture interrompue, fichiers incohérents : relancer maj.\n"
    assert sorted(p.name for p in data.iterdir()) == ["calendrier.json", "resultats.json"]
