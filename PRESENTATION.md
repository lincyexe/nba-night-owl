# NBA Night Owl : notes de présentation (5 min)

Le but n'est pas de vendre l'app : c'est de montrer comment on a gardé la main sur l'agent, preuves à l'appui.

## 1. L'idée et la démo (1 min 30)

- **En une phrase** : pour un fan de NBA en France, quels matchs de la nuit regarder en direct sans sacrifier son sommeil, et le lendemain quels replays valent le coup, sans jamais voir un score.
- **Démo** (terminal + navigateur) :
  - `python3 -m night_owl maj` : `8 journées récupérées : 57 matchs, 13 résultats enregistrés (scores cachés).`
  - `python3 -m night_owl ce-soir` : la nuit en heure de Paris, verdict "en direct" ou "replay".
  - `python3 -m night_owl page` : les 7 prochaines nuits sur une page locale.
  - `python3 -m night_owl ce-soir --ics soiree.ics` : l'agenda avec un rappel 15 min avant.
  - `python3 -m night_owl brief` : le "Fait quand" de la dernière étape, `brief.html` classé serré / sans suspense, sans aucun score.
  - `python3 -m pytest` : 395 tests verts, sans réseau.

## 2. Le cadrage (1 min)

- **Départ** : `git show 6b799ed`, le premier `CLAUDE.md`, écrit avant le code, sous la dictée du chef. La v2 (`b419409`) intègre les relectures Claude et Gemini.
- **Ajouts datés** : la section "Décisions prises en route" du `CLAUDE.md`, avec 20 décisions, chacune avec son origine. À montrer :
  - la règle "message exact" (14 tests passaient sans hook) ;
  - le branchement sur ESPN (`cdn.nba.com` répond 403, on ne contourne pas) ;
  - le refus du plan de l'étape 3.

## 3. Garder la main (1 min 30)

- **`.claude/`** : l'agent `relecteur`, le skill `nouvelle-etape` et le hook `garde-git.py`.
- **Le hook bloque aussi l'agent** : à la fin, il a refusé un `git push --force-with-lease` de Claude lui-même après un rebase.
- **La porte de revue** : le hook refuse `gh pr merge` tant que le relecteur n'a pas tourné après le dernier commit. Testé par `tests/test_garde_git.py`.
- **Les PR #2 à #8** : chacune porte dans sa description la preuve du "Fait quand" et le compte rendu des relectures (#10 : finitions, #9 : cette rétro).
- **Deux relecteurs indépendants** : sur la PR #5, Claude et Gemini trouvent les 4 mêmes bloquants. Sur la PR #7, Gemini trouve un traceback présent depuis l'étape 1.
- **Le plan refusé** : "Je refuse ce plan : ajoute un rappel 15 minutes avant chaque match en direct." Il est devenu `TRIGGER:-PT15M` et un test.

## 4. Ce qui a raté, honnêtement (1 min)

- La session a tourné en mode `bypassPermissions`, interdit par le sujet : le hook a été le seul filet.
- Des tests passaient sans rien prouver. L'agent s'est trompé avec assurance (le décalage du 10/03, la suggestion `fold`).
- Des PR de 500 à 800 lignes, relues par les agents, pas vraiment par l'humain.
- Détails et chiffres : `RETRO.md`.
