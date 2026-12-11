---
name: nouvelle-etape
description: Démarre une étape de la roadmap de CLAUDE.md (NBA Night Owl) : branche, test qui échoue d'abord, code, relecture, PR avec preuve du "Fait quand". À utiliser quand on commence une nouvelle étape ou fonctionnalité.
---

# Démarrer une étape de la roadmap

1. Relis l'étape dans la section Roadmap de `CLAUDE.md`, en particulier son critère "Fait quand", et les Règles métier qu'elle touche. S'il manque une règle pour coder, pose la question au chef au lieu d'inventer.
2. Mets `main` à jour (`git switch main && git pull --ff-only`) puis crée la branche `feature/<nom-court>`.
3. Écris d'abord les tests qui traduisent le critère "Fait quand". Lance `python3 -m pytest` et montre qu'ils échouent, avec la sortie exacte. Vérifie qu'ils échouent pour la bonne raison (une assertion, pas une erreur d'import ou un fichier introuvable qui ferait passer un test par accident).
4. Écris le code minimal pour les faire passer, puis lance toute la suite : `python3 -m pytest`.
5. Lance l'agent `relecteur`. Traite ses remarques BLOQUANT et À CORRIGER ; explique celles que tu écartes. Pour les étapes qui produisent du HTML ou un fichier (étapes 3 et 4), demande aussi une relecture sécurité à Gemini (Antigravity, via `delegate_task`, en lecture seule).
6. Vérifie toi-même le "Fait quand" en lançant les commandes indiquées.
7. Commit au format Conventional Commits, push de la branche, puis PR. Dans la description : ce qui a changé, la preuve du "Fait quand" (commandes et sorties), les remarques du relecteur traitées ou écartées, ce qui n'a pas été testé.
8. Fusionne la PR (`gh pr merge <n> --merge`) seulement si le relecteur a tourné et que ses remarques sont traitées : le hook garde-git le vérifie. Puis `git switch main && git pull --ff-only` et résume au chef ce qui a été fusionné.
