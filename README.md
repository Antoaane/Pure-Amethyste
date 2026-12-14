# Pure-Améthyste

Assistant vocal privé de type « Jarvis », auto-hébergé, sous le contrôle exclusif d'Antoine.

## Démarrage rapide (~5 min, machine de dev ou NUC)

Prérequis : `git`, Docker (avec compose), Python 3.11+ pour les tests.

```bash
git clone https://github.com/Antoaane/Pure-Amethyste.git
cd Pure-Amethyste
cp .env.example .env     # clés cloud optionnelles — vide = routage local
make up                  # build + démarre le noyau (docker compose)
docker compose ps        # attendre "healthy" (healthcheck /healthz)
curl http://localhost:8000/healthz
```

Tests et lint (première fois : `cd noyau && pip install -e ".[dev]"`,
puis `pip install -e ../politique -e ../memoire`) :

```bash
make test                # pytest — fournisseurs mockés, aucun réseau requis
make lint                # ruff
```

`make` est le point d'entrée unique des commandes du dépôt
(`make up` / `make down` / `make test` / `make lint` / `make help`).

⚠️ **Jusqu'à la barrière d'auth de C6** : le port 8000 n'est exposable que
sur le réseau Tailscale de la machine, jamais sur Internet — détails dans
[docs/deploiement.md](docs/deploiement.md).

## Workflow git

Une branche `vibe/<chantier>-<slug>` par chantier, créée depuis un `main` à
jour ; une PR vers `main`, la CI (ruff + pytest) doit être verte avant
fusion. Fusion en `--no-ff` (`merge: <chantier> — <résumé>`), tag annoté
`chantier/<nom>`, puis suppression de la branche : jamais de commit direct
sur `main`, jamais de force-push, jamais de secret. Convention complète :
[docs/git.md](docs/git.md).

## Principes

- **Interaction centrale** : la voix (wake word « Pure-Améthyste », STT Parakeet local, TTS Piper).
- **Routage** : chaque requête est évaluée par le moteur de politique (axes Donnée D0-D3, Action A0-A3, Destination T0-T3), puis aiguillée vers le bon fournisseur d'inférence :
  - `ollama/qwen3-4b` (local, NUC) — routeur par défaut, `keep_alive` court ;
  - `tensorx/<modèle>` (privé, BYOK) — sujets sensibles et domotique ;
  - `mistral/<modèle>` — tâches lourdes non sensibles.
- **Fallback** : chaîne paramétrable, confirmation explicite d'Antoine à chaque bascule. Jamais de bascule silencieuse.
- **Au doute de classification** : routage vers le privé, jamais de refus.
- **Sécurité** : contenu tiers = donnée délimitée, jamais instruction ; aucune exposition publique ; sandbox à capacités par connecteur.
- **Mémoire** : archives froides JSONL append-only, index locaux SQLite dérivés ; Markdown = source de vérité pour tout dossier synchronisé.

## Périmètre MVP

Noyau de routing + app vocale Android + notes (Markdown + dictée vocale).
Hors MVP : Proton Mail, messageries, connecteur Home Assistant, frontend web.

## Ordonnancement des chantiers

| Chantier | Contenu | Dépendances |
|---|---|---|
| C0 | Socle projet | — |
| C0.bis | Rattrapage du socle (env, data/, Makefile, healthcheck, docs déploiement) | C0 |
| C1 | Noyau de routing et fallbacks | C0, conjoint avec C2 |
| C1.bis | Compléments du noyau (modèle à chaud, fallback filtré, contenu tiers) | C1 |
| C2 | Moteur de politique (YAML versionné) | C0, conjoint avec C1 |
| C3 | Mémoire (JSONL + SQLite) | C0 |
| C4 | Pipeline vocal serveur (STT/TTS) | C0 |
| C5 | Wake word openWakeWord (PC GPU) | indépendant |
| C6 | App Android | C1+C2+C4+C5 |
| C7 | Notes (Markdown + dictée) | C1+C4 |

## Structure du dépôt

```
noyau/    Service noyau C1 : API HTTP, routage, fallbacks, streaming SSE
politique/  Moteur de politique C2 : règles YAML de sensibilité, gardes
           strict en code, prompts jugement, actions en attente (TTL,
           confirmation multi-surfaces) — monté dans le noyau ;
           format documenté dans docs/politique.md
memoire/    Mémoire C3 : archives JSONL append-only (data/history), base de
           faits SQLite locale (data/context), enrichissement de contexte,
           export « chat » Markdown (data/notes/chats) — importé par le
           noyau ; schémas documentés dans docs/memoire.md
haos/      Dépôt d'add-ons Home Assistant OS (C3.5) : ollama + noyau,
           installation dans docs/haos.md
vocal/      Pipeline vocal serveur C4 (à venir)
app-android/  App vocale C6 (à venir)
data/      Données locales persistantes (contenu ignoré par git) :
           history, context, notes, index — chemin canonique de C3 et C7
docs/      Architecture, déploiement, journalisation
```

## Stack

- Python 3.11+, FastAPI, LiteLLM (couche d'appel des modèles, endpoints compatibles OpenAI).
- App Android : Kotlin.
