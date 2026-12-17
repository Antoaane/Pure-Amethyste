# Add-ons Home Assistant OS (chantier C3.5)

Tester l'infra Pure-Améthyste (noyau + politique + mémoire) **sur le NUC
sous HAOS**, sous forme de deux add-ons locaux, avant le chantier C4
(vocal). HAOS n'exécute pas docker-compose : les services y sont des
add-ons installés depuis un **dépôt local** (le dossier `haos/` de ce
dépôt).

| Add-on | slug | Rôle |
|---|---|---|
| Pure-Améthyste Ollama | `ollama` | image officielle `ollama/ollama`, modèle `qwen3:4b` tiré au premier démarrage puis **gardé en RAM** (`OLLAMA_KEEP_ALIVE=-1`, warm-up au démarrage), port 11434 **interne** |
| Pure-Améthyste Noyau | `noyau` | dépôt GitHub cloné au tag `chantier/*`, API sur le port 8000 |

Réseau : les deux add-ons sont sur le réseau interne `hassio` — le
noyau atteint Ollama par son **hostname interne**. REX NUC : pour un
add-on LOCAL, le hostname convertit les soulignés du slug en **TIRETS**
— l'add-on Ollama (slug `ollama`) se résout en
`local-ollama`, pas `local_ollama` ni `ollama`. Le port **11434 n'est
jamais publié** (option abandonnée : tout reste interne au réseau
hassio) ; seul le port **8000 du noyau** est publié sur le NUC.

## 1. Prérequis

- Un NUC sous HAOS, joignable sur le réseau local ;
- l'add-on officiel **Samba share** (copie par partage réseau) **ou**
  un accès **SSH** à HAOS ;
- ce dépôt cloné sur ton ordinateur (le dossier `haos/`) ;
- ⚠️ le tag **`chantier/c35`** doit exister sur GitHub : fusionner la PR
  de ce chantier et poser le tag AVANT d'installer l'add-on noyau (il
  clone ce tag — voir « Mises à jour » plus bas).

## 2. Copier le dépôt d'add-ons sur le NUC

Le dossier `/addons` de HAOS est un emplacement de dépôts locaux : la
boutique y scanne chaque sous-dossier contenant un `repository.json`.

**Avec Samba** (add-on « Samba share » installé et démarré) :

1. Ouvrir le partage `\\<IP-du-NUC>\addons` ;
2. y créer un dossier `pure-amethyste` ;
3. y copier **le contenu de `haos/`** : `repository.json`,
   `README.md`, `ollama/`, `noyau/`.

**Avec SSH** :

```bash
ssh root@<IP-du-NUC> 'mkdir -p /addons/pure-amethyste'
scp -r haos/repository.json haos/README.md haos/ollama haos/noyau \
    root@<IP-du-NUC>:/addons/pure-amethyste/
```

## 3. Installer les add-ons (boutique)

1. **Paramètres → Apps → Boutique d'applications** : le dépôt
   « Pure-Améthyste (dépôt local) » apparaît (sinon, recharger la page) ;
2. installer **Pure-Améthyste Ollama** : la boutique construit le
   `Dockerfile` du dossier (`haos/ollama`) ;
3. installer **Pure-Améthyste Noyau** (idem, `haos/noyau` — le build
   clone le dépôt GitHub, quelques minutes).

## 4. Démarrer — Ollama d'abord

**Ordre : Ollama, puis noyau.**

1. **Démarrer l'add-on Ollama.** Au premier démarrage, il télécharge
   `qwen3:4b` (plusieurs Go — patienter ; les logs de l'add-on
   montrent la progression). Le modèle est persisté : jamais
   retéléchargé après mise à jour de l'add-on. À CHAQUE démarrage, un
   warm-up charge le modèle en RAM (quelques secondes dans les logs) :
   le `OLLAMA_KEEP_ALIVE=-1` du serveur le garde ensuite **en
   permanence** (~3 Go résidents, à compter dans le budget RAM du NUC —
   RAM partagée avec Home Assistant) : latence constante à la première
   requête, jamais ~8 s de reprise après déchargement ;
2. configurer puis **démarrer l'add-on Noyau** (options ci-dessous) ;
3. vérifier : `curl http://<IP-du-NUC>:8000/healthz` → `{"status": "ok"}`.

Arrêter un add-on depuis la boutique envoie SIGTERM : le noyau éteint
uvicorn proprement (requêtes en cours terminées, exit 0) — plus de
« exit 143 » dans les logs du supervisor.

Au démarrage automatique de HAOS, les deux se lancent (`boot: auto`) ;
si le noyau part avant qu'Ollama réponde, rien n'est perdu : le noyau
n'appelle le fournisseur qu'à la première requête, et une panne Ollama
déclenche la confirmation de fallback habituelle (jamais de bascule
silencieuse).

## 5. Options de l'add-on Noyau

| Option | Défaut | Effet |
|---|---|---|
| `TENSORX_API_KEY` | *(vide)* | clé TensorX (BYOK) — **jamais de secret en dur** |
| `MISTRAL_API_KEY` | *(vide)* | clé Mistral (cloud) — idem |
| `model` | `qwen3:4b` | modèle demandé à Ollama (tag réel tiré par l'add-on Ollama) |
| `keep_alive` | `-1` | `-1` = modèle jamais déchargé entre les requêtes ; cohérent avec le `-1` du serveur — une valeur courte court-circuiterait le `-1` serveur et réintroduirait la latence de reprise |
| `ollama_base_url` | `http://local-ollama:11434/v1` | adresse du serveur Ollama — hostname interne au tiret (convention add-ons locaux, voir ci-dessus) |
| `PA_POLITIQUE_REGLES` | `/app/politique/regles` | dossier des règles YAML de sensibilité (dans l'image ; surchargeable vers `/share/…`) |
| `PA_MEMOIRE_DATA` | `/share/pure-amethyste` | dossier data/ de la mémoire |

Ces options sont projetées par `run.sh` vers les **variables
d'environnement existantes** du dépôt (`TENSORX_API_KEY`,
`MISTRAL_API_KEY`, `PA_POLITIQUE_REGLES`, `PA_MEMOIRE_DATA` — voir
`.env.example`) ; `model`/`keep_alive`/`ollama_base_url` patchent le
`config.yaml` du noyau au démarrage (`routeur.ollama.*`).

Note : le `config.yaml` du dépôt vise docker-compose et porte
`qwen3-4b` ; l'add-on patche vers le **tag Ollama réel** (`qwen3:4b`)
tiré par l'add-on Ollama.

## 6. Données persistantes

Tout vit dans le partage HAOS `/share` (visible par Samba), dossier
`pure-amethyste` — le layout canonique du dépôt :

```
/share/pure-amethyste/
├── history/    # archives JSONL (C3, append-only)
├── context/    # base de faits SQLite locale (context.db)
├── notes/      # notes Markdown (C7) + exports « chat » (notes/chats/)
├── index/      # index dérivés (C3+, régénérables)
└── ollama/     # modèles Ollama (persistés entre mises à jour)
```

`run.sh` crée `history/`, `context/`, `notes/`, `index/` au démarrage.
Ces données restent **sur le NUC** — backup local uniquement, jamais de
synchronisation cloud, jamais de base binaire dans un dossier
synchronisé (convention du dépôt).

## 7. ⚠️ Sécurité : port 8000

Jusqu'à la barrière d'authentification (C6), l'API du noyau n'accepte
AUCUNE authentification. Le port 8000 publié par l'add-on ne doit être
joignable QUE depuis le réseau local et le réseau Tailscale du NUC —
**jamais de redirection de port Internet/box, jamais de proxy public**.
Vérifier le pare-feu de la box ; voir [docs/deploiement.md](deploiement.md).

## 8. Mises à jour de l'add-on noyau

L'add-on noyau **clone le dépôt GitHub au tag `chantier/*`** (défaut :
`chantier/c35ter`, surchargeable par
`docker build --build-arg VERSION=<tag|branche>`). Le supervisor HAOS
construit sans `--build-arg` :

- après chaque fusion de chantier + tag : mettre à jour `ARG VERSION`
  dans `haos/noyau/Dockerfile` (une ligne), recopier le dossier sur le
  NUC et « reconstruire » (désinstaller/réinstaller l'add-on dans la
  boutique) ;
- quand la CI publiera les images sur GHCR (plus tard), l'add-on
  passera sur un simple `FROM` — jamais de build parallèle (stratégie
  de [docs/deploiement.md](deploiement.md)).

## 9. Rollback (retour arrière)

1. Arrêter l'add-on Noyau, puis l'add-on Ollama ;
2. désinstaller les add-ons depuis la boutique (boutique → add-on →
   désinstaller) — les données dans `/share/pure-amethyste` **restent
   en place** (histoires, faits, notes, modèles) ;
3. pour repartir sur docker-compose sur le NUC (hors HAOS) ou tout
   effacer : supprimer `/share/pure-amethyste` via Samba/SSH.

## 10. Builds vérifiés en local (rapport)

Les deux Dockerfiles ont été buildés depuis la racine du dépôt
(machines de dev, Docker 28 / build intégré) :

```bash
docker build haos/ollama
docker build --build-arg VERSION=chantier/c3bis haos/noyau
```

- `haos/ollama` : **OK** — image `ollama/ollama:0.40.22` (tag vérifié),
  entrypoint `run.sh` (syntaxe bash validée dans l'image), binaire
  `ollama` présent ;
- `haos/noyau` : **OK** — clone du tag `chantier/c3bis` (dernier tag
  fusionné au moment du test ; `chantier/c35` — le défaut — sera
  posé à la fusion de CE chantier), installation des trois paquets
  (noyau, politique, memoire) identique à `noyau/Dockerfile`,
  entrypoint `run.sh`.

Vérifications complémentaires (C3.5.bis, correctifs de packaging REX
NUC) : `bash -n` sur les deux `run.sh` (syntaxe valide, LF purs), builds
des deux Dockerfiles refaits après les correctifs (warm-up + keep_alive
permanent côté Ollama, arrêt propre SIGTERM côté noyau) — OK. Le
hostname interne `local-ollama` (tiret) et le `keep_alive: -1` sont
observés réellement sur le NUC.

Test de fumée du conteneur noyau (image issue du build ci-dessus,
sans /data/options.json donc sur les défauts) :

- `GET /healthz` → `{"status": "ok", "ollama_model": "qwen3:4b"}` — le
  patch de config a bien remplacé le modèle du dépôt par le tag réel ;
- `/share/pure-amethyste` créé avec le layout canonique complet
  (`context`, `history`, `index`, `notes`) ;
- `config.yaml` patché : `base_url` vers le hostname interne de
  l'add-on Ollama, `model: qwen3:4b`, `keep_alive: -1` — le reste de la
  config intact.

## 11. Étape suivante (hors périmètre de ce chantier)

La validation réelle sur le NUC : copie du dépôt d'add-ons,
installation dans la boutique, premier démarrage (téléchargement du
modèle), `GET /healthz`, une requête SSE de bout en bout
(`noyau/scripts/test_sse_client.py --texte "bonjour" --auto-confirme`),
archives et export « chat » dans `/share/pure-amethyste`, puis
redémarrages pour vérifier la persistance. La marche à suivre est
ci-dessus (§2 à §7) ; noter tout écart dans un ticket du dépôt.
