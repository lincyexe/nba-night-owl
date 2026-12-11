"""The anti-spoiler morning brief (brief.html).

Finished games of the night are ranked "serré" or "sans suspense"; games
without a result are "match reporté". The page never contains a score, a
winner, a margin or the word "prolongation" (the chief's decision: "serré"
only), not even in its source. Error messages never repeat a score either.
"""

import json
from dataclasses import dataclass

from night_owl.labels import long_date, short_start
from night_owl.page import _e, render_document

TIGHT = "serré"
DULL = "sans suspense"
POSTPONED = "match reporté"
TIGHT_MARGIN = 7
MAX_POINTS = 999
RESULT_KEYS = ("id", "points_domicile", "points_exterieur", "prolongation")

BRIEF_STYLE = """
.tight .badge { background: var(--accent); }
.dull .badge { background: var(--replay); }
.postponed .badge { background: transparent; color: var(--muted); border: 1px solid var(--line); }
"""

GROUPS = [
    (TIGHT, "tight", "Serrés : les replays à regarder"),
    (DULL, "dull", "Sans suspense"),
    (POSTPONED, "postponed", "Matchs reportés"),
]


class ResultsError(Exception):
    """resultats.json is missing or invalid (message never contains a score)."""


@dataclass(frozen=True)
class Result:
    id: str
    home_points: int
    away_points: int
    overtime: bool


def _points(path, label, entry, key):
    value = entry[key]
    if type(value) is not int or not 0 <= value <= MAX_POINTS:  # bool and float refused
        raise ResultsError(f"{path} : {label}, \"{key}\" invalide (entier de 0 à {MAX_POINTS} attendu).")
    return value


def _parse_result(path, index, entry, known_ids, seen):
    label = f"résultat n°{index + 1}"
    if not isinstance(entry, dict):
        raise ResultsError(f"{path} : {label} n'est pas un objet JSON.")
    for key in RESULT_KEYS:
        if key not in entry:
            raise ResultsError(f"{path} : {label}, clé \"{key}\" manquante.")
    game_id = entry["id"]
    if not isinstance(game_id, str) or not game_id.strip():
        raise ResultsError(f"{path} : {label}, \"id\" doit être un texte non vide.")
    game_id = game_id.strip()
    if game_id not in known_ids:  # the id itself is never echoed (it could be unprintable)
        raise ResultsError(f"{path} : {label}, \"id\" absent du calendrier.")
    if game_id in seen:
        raise ResultsError(f"{path} : {label}, \"id\" en double.")
    home = _points(path, label, entry, "points_domicile")
    away = _points(path, label, entry, "points_exterieur")
    if not isinstance(entry["prolongation"], bool):
        raise ResultsError(f"{path} : {label}, \"prolongation\" doit être true ou false.")
    return Result(game_id, home, away, entry["prolongation"])


def load_results(path, known_ids):
    """Read and validate resultats.json; return {game id: Result}."""
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise ResultsError(
            f"{path} : fichier introuvable. Lancer \"python3 -m night_owl maj\" "
            "pour télécharger les résultats."
        ) from None
    except (ValueError, RecursionError):  # never show the parser message: it may quote a score
        raise ResultsError(f"{path} : JSON invalide.") from None
    except OSError:
        raise ResultsError(f"{path} : lecture impossible.") from None
    if not isinstance(raw, list):
        raise ResultsError(f"{path} : doit être une liste de résultats.")
    results = {}
    for index, entry in enumerate(raw):
        result = _parse_result(path, index, entry, known_ids, results)
        results[result.id] = result
    return results


def classify(result):
    """"serré" if the final margin is 7 or less or there was overtime, else "sans suspense"."""
    if result.overtime or abs(result.home_points - result.away_points) <= TIGHT_MARGIN:
        return TIGHT
    return DULL


def group_games(games, results):
    """Return {label: games in start order} for the three brief groups."""
    groups = {label: [] for label, _, _ in GROUPS}
    for game in sorted(games, key=lambda g: g.start):
        result = results.get(game.id)
        groups[POSTPONED if result is None else classify(result)].append(game)
    return groups


def render_brief(night, groups, updated_at):
    """Return brief.html for the night `night` (a date) and its grouped games."""
    header = [f'<p class="meta">Nuit du {_e(long_date(night))}, sans aucun score.</p>']
    if updated_at is not None:
        header.append(f'<p class="meta">Résultats mis à jour le {updated_at:%d/%m/%Y à %H:%M}</p>')
    body = []
    if not any(groups.values()):
        body.append(f'<p class="empty">Aucun match la nuit du {_e(long_date(night))}.</p>')
    for label, css, title in GROUPS:
        games = groups[label]
        if not games:
            continue
        body.extend(["<section>", f"<h2>{_e(title)}</h2>", "<ul>"])
        for game in games:
            body.append(
                f'<li class="game {css}">'
                f'<span class="time">{_e(short_start(game.start_paris))}</span>'
                f'<span class="teams">{_e(game.away)} @ {_e(game.home)}</span>'
                f'<span class="tv">{_e(game.broadcaster_label)}</span>'
                f'<span class="badge">{_e(label)}</span>'
                "</li>"
            )
        body.extend(["</ul>", "</section>"])
    return render_document(
        "Le brief du matin : quels replays valent le coup, sans rien te gâcher.",
        header,
        body,
        [
            "<p>Serré : un match resté accroché jusqu'au bout. Sans suspense : l'issue était vite claire. "
            "Reporté : pas de résultat final cette nuit.</p>",
            "<p>Source : ESPN (API publique non officielle), via la commande maj. "
            "Page générée sur ton ordinateur, sans aucun score.</p>",
        ],
        extra_style=BRIEF_STYLE,
    )
