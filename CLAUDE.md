# NBA Night Owl

## Contexte

Les matchs NBA se jouent la nuit en heure française. NBA Night Owl dit à un fan de NBA vivant en France quels matchs il peut regarder en direct sans sacrifier son sommeil, et, le lendemain matin, quels replays valent le coup, sans jamais lui révéler un score. Public : fans de NBA en France (étudiants, salariés) qui ont une heure de réveil à respecter.

## Fonctionnalités du MVP

- `python3 -m night_owl ce-soir` affiche les matchs de la nuit avec l'heure de début en heure de Paris (heure d'été gérée) et où les regarder.
- `python3 -m night_owl page` écrit une page web locale (`night-owl.html`, statique, ouverte dans le navigateur) avec les prochaines nuits, le diffuseur et le verdict.
- Chaque match reçoit un verdict "en direct" ou "replay" selon la règle de sommeil (voir Règles métier).
- L'utilisateur règle une heure de réveil par jour de la semaine et son sommeil minimum, modifiables à tout moment par une commande.
- Les matchs "en direct" s'exportent dans un fichier `.ics` importable dans un agenda, avec un rappel 15 minutes avant le début.
- `python3 -m night_owl brief` génère un fichier `brief.html` statique qui classe les matchs terminés de la nuit en "serré" ou "sans suspense", sans aucun score.

## Règles métier

- Heures source : les horaires du calendrier sont en heure de New York (`America/New_York`). L'affichage est en heure de Paris (`Europe/Paris`). La conversion passe par `zoneinfo`, jamais par un décalage fixe : les US et l'Europe ne changent pas d'heure le même jour.
- "La nuit du D" : tous les matchs dont le début, en heure de Paris, est entre D 18:00 (inclus) et D+1 12:00 (exclu).
  - `ce-soir --date D` affiche la nuit du D ; sans `--date`, D = la date du jour à Paris.
  - `brief --date D` classe la nuit du D-1 (D est la date du réveil) ; sans `--date`, D = la date du jour à Paris.
- Fin estimée d'un match : début + 2 h 30.
- Heure de réveil applicable : le premier instant strictement après la fin estimée où l'horloge de Paris affiche l'heure de réveil réglée pour ce jour de la semaine. Exemples : fin lundi 23:30 -> réveil du mardi ; fin mardi 04:00 -> réveil du mardi (si réveil après 04:00).
- Règle de sommeil : un match est "en direct" si (réveil applicable - fin estimée) >= sommeil minimum ; sinon "replay". C'est la seule règle : pas de quota de nuits par semaine.
- Sommeil minimum : 7 h par défaut, modifiable.
- Réglages par défaut (si `reglages.json` est absent) : réveil 07:30 du lundi au vendredi, 09:00 samedi et dimanche, sommeil minimum 7 h ; l'app l'indique par un message ("réglages par défaut utilisés").
- Match "serré" : écart final de 7 points ou moins, OU prolongation (quel que soit l'écart). Tous les autres matchs sont "sans suspense".
- Match de la nuit sans entrée dans `resultats.json` : affiché dans le brief avec la mention "match reporté", sans classement.
- Ordre d'affichage : par heure de début. Dans le brief : les serrés d'abord, puis les sans suspense, puis les reportés ; par heure de début dans chaque groupe.
- "Où regarder" vient uniquement du champ `diffusion` du calendrier. Avec `maj`, il est rempli depuis `data/diffusion.json` (fichier FR rempli à la main ; le match prime sur l'équipe à domicile, puis l'équipe à l'extérieur). Les diffuseurs américains d'ESPN sont ignorés. Champ vide ou absent : afficher "diffuseur inconnu", ne jamais deviner.
- Source des matchs : API publique non officielle d'ESPN (`site.api.espn.com`, sans clé, usage personnel ; elle peut changer sans préavis). Le site officiel `cdn.nba.com` refuse les programmes (403) : on ne contourne pas cette protection. `maj` télécharge les dates US de D-1 à D+N-1 (N = `--jours`, 7 par défaut, max 31) et remplace `data/calendrier.json` et `data/resultats.json`, tout ou rien. Il n'affiche jamais de score, même dans une erreur. Résultat écrit seulement pour un match terminé ; prolongation = période > 4.

## Formats de données

`data/calendrier.json` (heure de New York, sans fuseau dans la chaîne) :

```json
[
  {"id": "m1", "debut": "2027-01-20T19:30", "domicile": "Knicks", "exterieur": "Celtics", "diffusion": "beIN Sports 1"}
]
```

`data/resultats.json` :

```json
[
  {"id": "m1", "points_domicile": 112, "points_exterieur": 108, "prolongation": false}
]
```

`reglages.json` (personnel, dans `.gitignore` ; `reglages.example.json` est commité) :

```json
{
  "reveil": {"lundi": "07:30", "mardi": "07:30", "mercredi": "07:30", "jeudi": "07:30", "vendredi": "07:30", "samedi": "09:00", "dimanche": "09:00"},
  "sommeil_min_heures": 7
}
```

`data/diffusion.json` (personnel, dans `.gitignore` ; `data/diffusion.example.json` est commité) :

```json
{"equipes": {"Knicks": "<chaîne FR>"}, "matchs": {"espn-401909456": "<chaîne FR>"}}
```

`data/calendrier.json` et `data/resultats.json` sont produits par `maj` et ne sont pas commités ; un exemple fictif est dans `data/exemple/calendrier.json`.

Un résultat dont l'`id` n'existe pas dans le calendrier est une erreur. Un `id` présent deux fois dans le calendrier est une erreur. `id`, `domicile` et `exterieur` sont des textes non vides ; `diffusion` est un texte, `null` ou absent. Une heure `debut` qui n'existe pas à New York (saut du changement d'heure) est une erreur.

## Commandes

- `python3 -m night_owl ce-soir [--date AAAA-MM-JJ] [--ics fichier.ics]`
- `python3 -m night_owl reveil <jour> <HH:MM>` (jour : `lundi` ... `dimanche`)
- `python3 -m night_owl sommeil <heures>`
- `python3 -m night_owl maj [--date AAAA-MM-JJ] [--jours N]`
- `python3 -m night_owl brief [--date AAAA-MM-JJ] [--out brief.html]` (défaut : `brief.html`)
- `python3 -m night_owl page [--date AAAA-MM-JJ] [--jours N] [--out night-owl.html] [--sans-ouvrir]` (N nuits à partir de D, 7 par défaut, max 31)

## Non-objectifs

Ce que l'app ne fait pas, même si ça semble utile. Ne pas le proposer sans qu'on le demande.

- Pas de score, de vainqueur ni d'écart chiffré dans `brief.html`, ni dans son code source.
- Pas de JavaScript ni de ressource externe dans les pages générées (`brief.html`, `night-owl.html`).
- La page `night-owl.html` et le fichier `.ics` ne lisent jamais `resultats.json` : aucun score ne peut y entrer.
- Pas de connexion pendant `ce-soir`, `page`, `brief` ou les réglages : seul `maj` télécharge, à la demande ; les autres commandes lisent les fichiers JSON locaux. Pas de mise à jour automatique en tâche de fond.
- Pas de diffuseur deviné ni de diffuseur américain affiché.
- Pas de serveur web ni d'hébergement (pas de GitHub Pages).
- Pas de comptes utilisateurs ni d'identification.
- Pas d'installation en commande `night-owl` (pas de `pyproject.toml`) : on lance avec `python3 -m night_owl`.
- On ne demande pas le planning de l'utilisateur, seulement ses heures de réveil.
- Pas de badge "joueur français", pas de réveil "money time", pas de quota de nuits blanches.

## Contraintes techniques

- Langage et version : Python 3.14
- Bibliothèques autorisées : bibliothèque standard seulement pour l'app ; `pytest` pour les tests (déjà installé).
- Données : fichiers JSON décrits dans "Formats de données".
- Lancer l'app : `python3 -m night_owl <commande>`
- Lancer les tests : `python3 -m pytest` (doit passer avant toute PR)

## Style

- Langue : code Python (fonctions, variables, commentaires) en anglais ; noms de fichiers de données, clés JSON, commandes et messages à l'utilisateur en français, exactement comme écrits dans ce fichier.
- Typographie : pas de tirets longs, pas d'émojis, guillemets droits.
- Erreurs : jamais d'échec silencieux ni de traceback. Message clair sur stderr et code de sortie 1 (fichier absent, JSON invalide, date ou heure mal écrite, jour inconnu).
- Toute donnée insérée dans du HTML passe par `html.escape`.
- Les tests ne dépendent jamais de l'heure réelle : la date "maintenant" est passée en paramètre.

## Workflow

- Branche `main` : jamais de commit ni de push direct. Une branche par changement (`feature/...`, `fix/...`, `docs/...`).
- Commits au format Conventional Commits (`feat: ...`, `fix: ...`, `test: ...`, `docs: ...`).
- Pour chaque changement : un test qui échoue d'abord, puis le code, puis la suite complète.
- Claude peut commiter, pousser ses branches, ouvrir les PR et les fusionner (délégation du chef), seulement après que l'agent `relecteur` a tourné et que ses remarques sont traitées. Le chef garde la main : il peut refuser ou annuler une fusion.
- Ordre des priorités : 1. des tests rouges sur `main` se réparent avant tout ; 2. l'étape en cours de la roadmap ; 3. le reste.

## Outils : quand les utiliser

- Après toute modification de code, avant la PR : lancer l'agent `relecteur` (`.claude/agents/relecteur.md`) et traiter ses remarques.
- Pour démarrer une étape de la roadmap, utiliser le skill `nouvelle-etape` (`.claude/skills/nouvelle-etape/SKILL.md`).
- Pour les étapes qui lisent le réseau ou produisent du HTML ou un fichier (2b, 2c, 3 et 4) : deuxième relecture sécurité par Gemini (Antigravity), en lecture seule.
- Hook en place : `.claude/hooks/garde-git.py` (PreToolUse sur Bash) bloque les push vers `main`, les push forcés, les commits sur `main`, toute commande qui touche un fichier `.env`, et sert de porte de revue : `gh pr merge` n'est autorisé que si l'agent `relecteur` a tourné dans la session (lu dans la transcription). Testé par `tests/test_garde_git.py`. Limite connue : le hook ne voit que Bash, pas les outils Edit et Write. La lecture de `.env` par l'outil Read est refusée dans `.claude/settings.json`.
- Une consigne donnée deux fois dans la conversation est écrite ici, avec sa date.

## Garde-fous

- Ne jamais lire, afficher ni commiter de fichier `.env` ou de secret.
- Ne jamais lancer `git push --force`, ni pousser ou commiter directement sur `main`, ni fusionner une PR sans relecture par l'agent `relecteur`.
- Demander avant d'installer une dépendance.
- Pas de données personnelles réelles dans les exemples ni les tests : équipes et matchs fictifs ou publics, aucun nom de personne.

## Roadmap

### Étape 0 : outils
- Objectif : installer le circuit de qualité avant la première ligne de code.
- Livrables : `.claude/agents/relecteur.md`, `.claude/skills/nouvelle-etape/SKILL.md`, `.claude/hooks/garde-git.py`, `.claude/settings.json`, `.gitignore`.
- Fait quand : `echo '{"tool_input": {"command": "git push origin main"}}' | python3 .claude/hooks/garde-git.py; echo $?` affiche un refus et `2`, la même commande avec `git status` affiche `0`, et le relecteur et le skill apparaissent dans Claude Code.

### Étape 1 : matchs en heure de Paris
- Objectif : lire le calendrier et afficher les matchs de la nuit en heure de Paris, avec le diffuseur.
- Livrables : `night_owl/schedule.py`, `night_owl/__main__.py`, commande `ce-soir`, `data/exemple/calendrier.json` (à copier dans `data/` ou remplacé par `maj`), tests.
- Fait quand : `python3 -m pytest` passe, dont : un match à 19:30 à New York le 17/03/2027 s'affiche à 00:30 à Paris le 18/03 (décalage de 5 h : US à l'heure d'été depuis le 14/03, Europe seulement le 28/03) ; un match à 19:30 le 20/01/2027 s'affiche à 01:30 le 21/01 (décalage de 6 h) et fait partie de la nuit du 20/01 ; un match sans `diffusion` affiche "diffuseur inconnu". `python3 -m night_owl ce-soir --date 2027-01-20` affiche la liste (après copie de `data/exemple/calendrier.json` dans `data/`).

### Étape 2 : règle de sommeil et réglages
- Objectif : donner le verdict "en direct" ou "replay" à chaque match selon les heures de réveil.
- Livrables : `night_owl/sleep.py`, commandes `reveil` et `sommeil`, `reglages.example.json`, tests.
- Fait quand : `python3 -m pytest` passe, dont : match lundi 21:00 Paris (fin 23:30), réveil mardi 07:30, 7 h -> "en direct" ; match mardi 01:30 (fin 04:00), réveil mardi 08:00 -> "replay" ; fin à exactement 7 h 00 du réveil -> "en direct" ; sans `reglages.json`, les réglages par défaut sont utilisés avec un message. `python3 -m night_owl reveil lundi 07:30` modifie `reglages.json` et `reveil lundii 07:30` échoue avec un message et le code 1.

### Étape 2b : vraies données NBA (ESPN)
- Objectif : remplacer le calendrier écrit à la main par les vrais matchs, sans jamais afficher un score.
- Livrables : `night_owl/nba.py`, commande `maj`, `data/diffusion.example.json`, `data/exemple/calendrier.json`, tests sans réseau (`tests/test_nba.py`).
- Fait quand : `python3 -m pytest` passe sans réseau, dont : 2026-12-11T00:00Z donne `debut` "2026-12-10T19:00" ; période 5 = prolongation ; aucun score (187, 143) dans la sortie de `maj` ; réseau coupé, HTTP 503, JSON invalide, échec au 3e jour ou échec d'écriture du 2e fichier -> code 1 et anciens fichiers inchangés. En vrai : `python3 -m night_owl maj` affiche le résumé sans score et `ce-soir` affiche les matchs réels de la nuit en heure de Paris.

### Étape 2c : la soirée sur une page web locale
- Objectif : voir les prochaines nuits dans le navigateur plutôt que dans le terminal, sans serveur ni hébergement.
- Livrables : `night_owl/page.py`, `night_owl/labels.py`, commande `page`, tests (`tests/test_page.py`).
- Fait quand : `python3 -m pytest` passe, dont : heures de Paris, diffuseur et badge "en direct"/"replay" dans la page ; nom d'équipe `<b>` échappé ; aucune balise `<script>`, aucun attribut `on...=`, aucun `src`/`href` ; avec un `resultats.json` à 187 et 143, aucun des deux nombres ni l'écart dans la page ; calendrier absent -> code 1 et pas de page ; `--out` qui ne finit pas par `.html` (ex. `data/calendrier.json`) refusé. En vrai : `python3 -m night_owl page` ouvre les vrais matchs des 7 prochaines nuits dans le navigateur.

### Étape 3 : export .ics
- Objectif : exporter les matchs "en direct" dans un agenda.
- Livrables : `night_owl/ics.py`, option `ce-soir --ics fichier.ics`, tests.
- Fait quand : `python3 -m pytest` passe, dont un test qui vérifie `BEGIN:VCALENDAR`, un `VEVENT` par match "en direct" et aucun pour les "replay", `DTSTART` et `DTEND` (début + 2 h 30) en UTC (suffixe `Z`), `UID` = `<id>@night-owl`, `SUMMARY` = "<exterieur> @ <domicile>", et un rappel 15 minutes avant chaque match "en direct" (`VALARM` avec `TRIGGER:-PT15M`). Bonus démo : import dans un agenda.

### Étape 4 : brief du matin anti-spoiler
- Objectif : générer `brief.html`, qui classe les matchs terminés sans rien révéler.
- Livrables : `night_owl/brief.py`, commande `brief`, tests.
- Fait quand : `python3 -m pytest` passe, dont : avec des scores de test uniques (ex. 187 et 143), aucun des deux nombres ni l'écart n'apparaît dans `brief.html` ; aucune balise `<script>` ; "prolongation à 12 points d'écart" -> serré ; "8 points sans prolongation" -> sans suspense ; match sans résultat -> "match reporté" ; un nom d'équipe contenant `<b>` est échappé. `python3 -m night_owl brief --date 2027-01-21` produit un HTML avec `<meta charset="utf-8">`.

## Décisions prises en route

- 11/12 : cadrage rempli par Claude sous la dictée du chef de projet humain ; toutes les règles métier viennent de lui (origine : le chef, pour gagner du temps).
- 11/12 : brief sans aucun score, même caché (option a) ; le code source d'une page révèle tout ce qu'elle contient (origine : le chef, après discussion sur le spoiler caché).
- 11/12 : quota de nuits blanches remplacé par la seule règle de sommeil basée sur l'heure de réveil par jour (origine : le chef, "on ne demande pas le planning des gens").
- 11/12 : Claude commite et pousse ses branches lui-même ; l'humain garde la fusion dans `main` (origine : le chef).
- 11/12 : "nuit du D" = D 18:00 -> D+1 12:00 heure de Paris ; sommeil minimum 7 h ; réglages par défaut si absents ; match sans résultat = "match reporté" (origine : questions des relecteurs Claude et Gemini sur la v1, tranchées par le chef).
- 11/12 : ajout de l'étape 0 outils, des formats JSON, de la règle de langue et des commandes (origine : relecture Gemini de la v1, qui a vu que les outils et les formats n'étaient installés ni décrits nulle part).
- 11/12 : pas de jour "off" : chaque jour a une heure de réveil (origine : le chef).
- 11/12 : la PR #1 a été fusionnée par Claude sur ordre explicite du chef, écart à la règle "seul l'humain fusionne" ; à partir de l'étape 0, le hook bloque `gh pr merge` pour que la règle soit imposée et non seulement écrite (origine : le chef a laissé Claude trancher le point de décision du plan).
- 11/12 : Claude fusionne lui-même les PR, par délégation du chef ; le blocage de `gh pr merge` devient une porte de revue (fusion autorisée seulement après l'agent `relecteur`) pour garder une règle imposée et non seulement écrite (origine : le chef, "modifie le hook pour ce projet et fais toi les choses").
- 11/12 : id en double, types invalides et heure inexistante à New York sont des erreurs du calendrier (origine : relecteur de l'étape 1 ; id en double décidé par Claude en l'absence du chef, confirmé par le chef le 11/12).
- 11/12 : sommeil minimum accepté entre 0 (exclu) et 24 h (inclus), décimales permises ; un réveil réglé dans le saut d'heure d'été de Paris passe au jour suivant ; verdict affiché en fin de ligne (" - en direct" / " - replay") (origine : questions de Gemini sur la PR #4, options conservatrices validées par Claude ; bornes du sommeil et réveil dans le saut d'heure d'été confirmés par le chef le 11/12 ; format du verdict non confirmé).
- 11/12 : formats stricts partout : `re.fullmatch` avec des chiffres ASCII `[0-9]` (origine : le relecteur a vu passer "07:30\n" et des chiffres arabes-indiens dans la PR #4 de Gemini ; même défaut corrigé dans le code de l'étape 1).
- 11/12 : on se branche aux vraies données NBA via l'API publique d'ESPN (non officielle, usage perso) ; diffuseurs FR dans un fichier rempli à la main ; étape placée juste après l'étape 2 ; le non-objectif "pas de téléchargement" est remplacé par "seul `maj` télécharge, à la demande" (origine : le chef, "branche-toi à la NBA" ; cdn.nba.com refuse les programmes).
- 11/12 : `--jours N` = N jours à partir de D, plus D-1 pour le brief du matin (N+1 requêtes, 7 par défaut) (origine : deux tests de Claude se contredisaient sur le sens de N).
- 11/12 : un test qui vérifie un refus doit vérifier le message exact, pas seulement le code de sortie (origine : 14 tests du hook passaient alors que le script n'existait pas, car Python sort aussi en code 2 sur un fichier introuvable).
- 11/12 : `maj` traite ESPN comme une entrée non fiable : réponse plafonnée à 5 Mo, redirections limitées à `https://site.api.espn.com`, id ESPN en chiffres ASCII seulement, 2e occurrence de l'heure répétée à New York refusée, aucun résultat pour un match annulé, reporté ou forfait même marqué terminé, calendrier vérifié par `load_games` avant d'être écrit, et restauration du 1er fichier si le 2e ne s'écrit pas (origine : relectures croisées du `relecteur` Claude et de Gemini sur l'étape 2b, qui ont trouvé les mêmes 4 bloquants).
- 11/12 : la sortie de `ce-soir` s'affiche aussi sur une page web : page HTML statique générée sur l'ordi et ouverte dans le navigateur (commande `page`), pas de serveur ni d'hébergement, pas de JavaScript (origine : le chef, "fais en sorte que tout cela s'affiche sur une page web" ; plan de l'étape 2c accepté sans correction).
- 11/12 : plan de l'étape 3 refusé par le chef avec la correction "Je refuse ce plan : ajoute un rappel 15 minutes avant chaque match en direct." ; chaque événement du `.ics` porte une alarme 15 minutes avant le début (origine : le chef, premier plan refusé du projet).
- 11/12 : le brief affiche seulement "serré", jamais "prolongation" : dire qu'il y a eu prolongation en révèle plus que "serré" ; le mot n'apparaît nulle part dans `brief.html`. Les erreurs de `resultats.json` ne répètent jamais une valeur de points (origine : le chef, "serré seulement pas prolongation", en validant le plan de l'étape 4).
- 11/12 : un nom `--out` ou `--ics` illisible (pas en UTF-8, caractère de contrôle ou de format comme U+202E qui inverse l'affichage) est refusé sans être répété ; conséquence acceptée : un émoji composé avec U+200D dans un nom de fichier est refusé aussi (origine : relecteur des étapes 4 et finitions ; choix prudent de Claude, à confirmer par le chef).
