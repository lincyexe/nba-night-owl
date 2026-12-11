<img src="assets/icon.svg" width="64" height="64" alt="">

# NBA Night Owl

Pour un fan de NBA en France : quels matchs de la nuit regarder en direct sans sacrifier son sommeil, et lesquels voir en replay le lendemain, sans jamais se faire spoiler un score. Tout tourne sur ton ordinateur, en ligne de commande (Python 3.14, bibliothèque standard).

```sh
python3 -m night_owl maj                 # télécharge les matchs (D-1 à D+6), aucun score affiché
python3 -m night_owl reveil lundi 07:30  # ton heure de réveil, jour par jour
python3 -m night_owl sommeil 7           # sommeil minimum en heures
python3 -m night_owl ce-soir             # matchs de la nuit en heure de Paris : en direct ou replay
python3 -m night_owl page                # les 7 prochaines nuits sur une page web locale (navigateur)
python3 -m night_owl ce-soir --ics soiree.ics  # matchs en direct dans un agenda, rappel 15 min avant
python3 -m night_owl brief               # brief.html : les replays de la nuit, serrés ou sans suspense, sans score
python3 -m pytest                        # tests (sans réseau)
```

Où regarder : remplis `data/diffusion.json` (modèle : `data/diffusion.example.json`), sinon "diffuseur inconnu".

Données : API publique non officielle d'ESPN (`site.api.espn.com`), sans clé, pour un usage personnel ; elle peut changer sans préavis. Sans réseau, copie `data/exemple/calendrier.json` dans `data/`.

Projet réalisé pendant le workshop vibecoding Epitech ; cadrage et règles dans [CLAUDE.md](CLAUDE.md).

Le rappel 15 minutes avant le match est respecté par Apple Calendrier, Outlook et Thunderbird ; Google Agenda l'ignore à l'import et applique ses propres rappels par défaut.
