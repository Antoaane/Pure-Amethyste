# Déploiement Pure-Améthyste

## Démarrage local complet (NUC ou machine de dev)

Prérequis : `git`, Docker (avec le plugin compose), Python 3.11+ pour les
tests. Tout se fait depuis la racine du dépôt.

```bash
git clone https://github.com/Antoaane/Pure-Amethyste.git
cd Pure-Amethyste

cp .env.example .env        # remplir les clés si routage cloud souhaité
                            # (vide = routage local ollama uniquement)

make up                     # = docker compose up -d --build
docker compose ps           # noyau doit passer à "healthy" (healthcheck /healthz)
curl http://localhost:8000/healthz
# → {"status": "ok", "ollama_model": "qwen3-4b"}
```

Pour un Ollama local utilisé par le routeur, l'endpoint par défaut est
`http://localhost:11434/v1` (modèle `qwen3-4b`, `keep_alive` court — RAM
partagée avec Home Assistant). Le conteneur noyau atteint l'hôte par
`localhost` : si Ollama tourne sur la même machine en dehors de Docker,
adapter `routeur.ollama.base_url` dans `noyau/config/config.yaml`
(`http://host.docker.internal:11434/v1` sous Docker Desktop).

Tests et lint (la première fois : `cd noyau && pip install -e ".[dev]"`, puis
`pip install -e ../politique -e ../memoire` — le moteur de politique C2 et la
mémoire C3 sont montés dans le noyau) :

```bash
make test                   # = pytest (fournisseurs mockés, pas de réseau)
make lint                   # = ruff check
```

Client de test SSE :

```bash
python noyau/scripts/test_sse_client.py --texte "résume ce document" --auto-confirme
```

Arrêt : `make down`.

### Politique de sensibilité (C2)

Les règles YAML vivent dans `politique/regles/` (montées en lecture seule
dans le conteneur : éditables sans rebuild, rechargées au redémarrage).
Un YAML invalide **empêche le noyau de démarrer** — tous les problèmes
sont listés dans les logs. Format et invariants :
[docs/politique.md](politique.md). Le chemin est paramétrable via
`politique.regles` dans `noyau/config/config.yaml` ou `PA_POLITIQUE_REGLES`
(voir `.env.example`).

### Mémoire (C3)

La mémoire est active par défaut (`memoire.active: true` de
`noyau/config/config.yaml`) : archives JSONL append-only dans
`data/history`, base de faits SQLite locale dans `data/context/context.db`,
export « chat » dans `data/notes/chats` (`POST /v1/sessions/{id}/chat`).
Tout est **local au NUC** (bind mount `./data:/app/data`) : inclus dans le
backup local, jamais synchronisé — `context.db` n'est jamais copié dans un
dossier synchronisé. Schémas et API : [docs/memoire.md](memoire.md).
Dossier paramétrable : `memoire.data` de la config ou `PA_MEMOIRE_DATA`.

### Layout des données

`data/` (créé par le dépôt, contenu ignoré par git) est le chemin canonique :

| Dossier | Propriétaire futur | Contenu |
|---|---|---|
| `data/history` | C3 | historique JSONL append-only par session |
| `data/context` | C3 | contexte de session (Markdown = source de vérité) |
| `data/notes` | C7 | notes Markdown (synchronisables vers Proton Drive) |
| `data/index` | C3 | index SQLite **dérivés, regénérables** — jamais dans un dossier synchronisé |

C'est un **bind mount** (`./data:/app/data`) : les fichiers restent sur le
système de fichiers de l'hôte, visibles pour la sauvegarde et la
synchronisation. Les services futurs (C3, C7) monteront le même dossier.

## ⚠️ Exposition réseau : port 8000 réservé au réseau Tailscale

**Jusqu'à la barrière d'authentification (C6)**, l'API du noyau n'accepte
AUCUNE authentification : quiconque atteint le port peut envoyer des
requêtes, lire la config de routage et trancher des confirmations.

- Le port `8000` publié par compose ne doit être joignable QUE depuis le
  réseau Tailscale de la machine (et `localhost`) ;
- aucun port ouvert sur Internet, aucun `ports:` ajouté sans ce cadre ;
- quand C6 livrera le token d'appairage par appareil (header sur toutes les
  routes du noyau), cette contrainte se relâchera à Tailscale + token —
  jamais sur Internet.

## Packaging Home Assistant OS (stratégie, sans implémentation)

Objectif : **les mêmes images Docker servent les deux cibles** — le NUC sous
Home Assistant OS (add-ons) et le déploiement docker-compose classique.

Principe : le dépôt standard de services (`docker-compose.yml`, `Makefile`)
reste la source de vérité ; le packaging HAOS est une coquille de
distribution par-dessus les images existantes, pas une seconde façon de
builder. Concrètement, quand le premier add-on sera réellement packagé
(au plus tôt avec C4, quand le deuxième service Python existera) :

- un dossier `haos/` à la racine contiendra un **dépôt d'add-ons** HA :
  `haos/repository.json` + un sous-dossier par add-on
  (`haos/noyau/`, `haos/vocal/`, …) ;
- chaque add-on est décrit par son `config.yaml` HA (nom, version, `arch`,
  `ports`, `map`, `options`/`schema`) et un `Dockerfile` d'une ligne qui
  fait `FROM` l'image du service correspondant (construite par la CI du
  dépôt) — jamais de build parallèle ;
- les options utilisateur (clés d'API, chemins, tailles) transitent par
  `options.json` + `schema.json` HA, mappées vers les variables
  d'environnement existantes (`.env.example` reste la documentation des
  variables : `MISTRAL_API_KEY`, `TENSORX_API_KEY`, puis `PA_<SERVICE>_*`) ;
- les données persistent dans le partage HA `addon_config`/`share` mappé
  vers le même layout `data/` (history, context, notes, index) ;
- la CI GitHub Actions (déjà en place pour lint + pytest) publiera les
  images sur le registre GHCR du dépôt, taggées par chantier, ce que les
  `FROM` des add-ons consommeront.

Règle d'architecture qui reste vraie dans les deux cibles : Markdown =
source de vérité pour tout dossier synchronisé ; SQLite uniquement dans
`data/index` (dérivé, regénérable) ; JSONL append-only pour les archives
froides.

## Journalisation

Chaque service émet du JSON sur stdout — convention complète dans
[docs/journalisation.md](journalisation.md). `docker compose logs` suffit
à l'exploitation au MVP.
