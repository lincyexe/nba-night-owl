# NBA Night Owl

## Contexte

Les matchs NBA se jouent la nuit en heure française. NBA Night Owl dit à un fan de NBA vivant en France quels matchs il peut regarder en direct sans sacrifier son sommeil, et, le lendemain matin, quels replays valent le coup, sans jamais lui révéler un score. Public : fans de NBA en France (étudiants, salariés) qui ont une heure de réveil à respecter.

## Fonctionnalités du MVP

- `night-owl ce-soir` affiche les matchs de la nuit avec l'heure de début en heure de Paris (heure d'été gérée) et où les regarder.
- Chaque match reçoit un verdict "en direct" ou "replay" selon la règle de sommeil (voir Règles métier).
- L'utilisateur règle une heure de réveil par jour de la semaine, modifiable à tout moment par une commande.
- Les matchs "en direct" s'exportent dans un fichier `.ics` importable dans un agenda.
- `night-owl brief` génère un fichier `brief.html` statique qui classe les matchs terminés de la nuit en "serré" ou "sans suspense", sans aucun score.

## Règles métier

- Heures source : les horaires du calendrier sont en heure de New York (`America/New_York`). L'affichage est en heure de Paris (`Europe/Paris`). La conversion passe par `zoneinfo`, jamais par un décalage fixe : les US et l'Europe ne changent pas d'heure le même jour.
- Fin estimée d'un match : début + 2 h 30.
- Heure de réveil applicable : celle du jour (heure de Paris) du premier réveil qui suit la fin estimée du match.
- Règle de sommeil : un match est "en direct" si (heure de réveil applicable - fin estimée) >= sommeil minimum ; sinon "replay". C'est la seule règle : pas de quota de nuits par semaine.
- Sommeil minimum : réglable, 7 h par défaut (valeur proposée par Claude, à valider).
- Match "serré" : écart final de 7 points ou moins, OU prolongation (quel que soit l'écart). Tous les autres matchs sont "sans suspense".
- Ordre du brief : les matchs serrés d'abord, puis les matchs sans suspense ; dans chaque groupe, par heure de début.
- "Où regarder" vient uniquement du champ `diffusion` du fichier de calendrier, rempli à la main. Si le champ est vide : afficher "diffuseur inconnu", ne jamais deviner.

## Non-objectifs

Ce que l'app ne fait pas, même si ça semble utile. Ne pas le proposer sans qu'on le demande.

- Pas de score, de vainqueur ni d'écart chiffré dans `brief.html`, ni dans son code source.
- Pas de JavaScript dans `brief.html`.
- Pas d'API en direct ni de téléchargement des matchs : les données sont des fichiers JSON locaux.
- Pas de serveur web ni d'hébergement (pas de GitHub Pages).
- Pas de comptes utilisateurs ni de connexion.
- On ne demande pas le planning de l'utilisateur, seulement ses heures de réveil.
- Pas de badge "joueur français", pas de réveil "money time", pas de quota de nuits blanches.

## Contraintes techniques

- Langage et version : Python 3.14
- Bibliothèques autorisées : bibliothèque standard seulement pour l'app ; `pytest` pour les tests (déjà installé).
- Données :
  - `data/calendrier.json` : matchs (id, date et heure de New York, équipe à domicile, équipe à l'extérieur, diffusion).
  - `data/resultats.json` : résultats (id du match, points domicile, points extérieur, prolongation oui/non).
  - `reglages.json` : heures de réveil par jour et sommeil minimum. Fichier personnel, dans `.gitignore` ; un `reglages.example.json` est commité.
- Lancer l'app : `python3 -m night_owl <commande>`
- Lancer les tests : `python3 -m pytest` (doit passer avant toute PR)

## Style

- Langue du code et des messages : code, noms et commentaires en anglais ; messages à l'utilisateur en français.
- Typographie : pas de tirets longs, pas d'émojis, guillemets droits.
- Erreurs : jamais d'échec silencieux ; un message clair pour l'utilisateur (fichier absent, JSON invalide, heure mal écrite).
- Toute donnée insérée dans du HTML passe par `html.escape`.
- Les tests ne dépendent jamais de l'heure réelle : la date "maintenant" est passée en paramètre.

## Workflow

- Branche `main` : jamais de commit ni de push direct. Une branche par changement (`feature/...`, `fix/...`, `docs/...`).
- Commits au format Conventional Commits (`feat: ...`, `fix: ...`, `test: ...`, `docs: ...`).
- Pour chaque changement : un test qui échoue d'abord, puis le code, puis la suite complète.
- Claude peut commiter, pousser ses branches et ouvrir les PR. Seul l'humain fusionne dans `main`, après relecture du diff.
- Ordre des priorités : 1. des tests rouges sur `main` se réparent avant tout ; 2. l'étape en cours de la roadmap ; 3. le reste.

## Outils : quand les utiliser

- Après toute modification de code, avant la PR : lancer l'agent `relecteur` et traiter ses remarques.
- Pour démarrer une étape de la roadmap, utiliser le skill `nouvelle-etape`.
- Hook en place : (à installer à l'étape outils) blocage des push vers `main`, des push forcés et de la lecture de `.env`.
- Une consigne donnée deux fois dans la conversation est écrite ici, avec sa date.

## Garde-fous

- Ne jamais lire, afficher ni commiter de fichier `.env` ou de secret.
- Ne jamais lancer `git push --force`, ni fusionner dans `main`.
- Demander avant d'installer une dépendance.
- Pas de données personnelles réelles dans les exemples ni les tests : équipes et matchs fictifs ou publics, aucun nom de personne.

## Roadmap

### Étape 1 : matchs en heure de Paris
- Objectif : lire le calendrier et afficher les matchs de la nuit en heure de Paris, avec le diffuseur.
- Livrables : `night_owl/schedule.py`, commande `ce-soir`, `data/calendrier.json` d'exemple, tests.
- Fait quand : `python3 -m pytest` passe, dont un test où un match à 19:30 à New York le 17/03/2027 s'affiche à 00:30 à Paris le 18/03 (décalage de 5 h : US à l'heure d'été depuis le 14/03, Europe seulement le 28/03), et un autre où un match à 19:30 le 20/01/2027 s'affiche à 01:30 le 21/01 (décalage de 6 h) ; `python3 -m night_owl ce-soir --date 2027-01-20` affiche la liste.

### Étape 2 : règle de sommeil et réglages
- Objectif : donner le verdict "en direct" ou "replay" à chaque match selon les heures de réveil.
- Livrables : `night_owl/sleep.py`, commande `reveil <jour> <HH:MM>`, `reglages.example.json`, tests.
- Fait quand : `python3 -m pytest` passe, dont un test où un match à 01:30 (Paris, fin 04:00) avec réveil à 08:00 et 7 h minimum donne "replay" et un match à 21:00 (fin 23:30) donne "en direct" ; `python3 -m night_owl reveil lundi 07:30` modifie `reglages.json` et `ce-soir` affiche les verdicts.

### Étape 3 : export .ics
- Objectif : exporter les matchs "en direct" dans un agenda.
- Livrables : `night_owl/ics.py`, commande `ce-soir --ics fichier.ics`, tests.
- Fait quand : `python3 -m pytest` passe (le fichier contient un `VEVENT` par match "en direct", heures en UTC) et le fichier généré s'importe dans Google Agenda avec les bonnes heures (vérifié à la main).

### Étape 4 : brief du matin anti-spoiler
- Objectif : générer `brief.html`, qui classe les matchs terminés sans rien révéler.
- Livrables : `night_owl/brief.py`, commande `brief --date AAAA-MM-JJ --out brief.html`, tests.
- Fait quand : `python3 -m pytest` passe, dont un test qui vérifie qu'aucun score de `resultats.json` n'apparaît dans `brief.html`, un test "prolongation à 12 points d'écart = serré", un test "8 points sans prolongation = sans suspense" et un test d'échappement HTML ; le fichier s'ouvre dans un navigateur.

## Décisions prises en route

- 11/12 : cadrage rempli par Claude sous la dictée du chef de projet humain ; toutes les règles métier viennent de lui (origine : le chef, pour gagner du temps).
- 11/12 : brief sans aucun score, même caché (option a) ; le code source d'une page révèle tout ce qu'elle contient (origine : le chef, après discussion sur le spoiler caché).
- 11/12 : quota de nuits blanches remplacé par la seule règle de sommeil basée sur l'heure de réveil par jour (origine : le chef, "on ne demande pas le planning des gens").
- 11/12 : Claude commite et pousse ses branches lui-même ; l'humain garde la fusion dans `main` (origine : le chef).
