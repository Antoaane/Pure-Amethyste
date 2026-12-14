# Mémoire et historique (chantier C3)

La mémoire du harness : historisation intégrale des conversations en
archives froides JSONL, base de contexte locale enrichie pendant les
sessions, export d'une conversation en « chat » Markdown sur demande.

- Paquet : `memoire/` — **API Python interne, importée par le noyau**
  (choix d'architecture ci-dessous).
- Données : `data/` (local au NUC, bind mount, jamais synchronisé).

## Choix d'architecture : API Python interne (import)

La spec laissait le choix entre API Python interne et HTTP interne au
réseau docker. **Retenu : l'import**, comme pour la politique (C2) :

- le noyau appelle la mémoire **à chaque requête et réponse** : pas de
  saut réseau sur ce chemin critique ;
- **un seul écrivain** SQLite et un seul processus qui écrit les
  archives (le noyau) — pas de concurrence à gérer ;
- le dossier `data/` est déjà monté dans le conteneur noyau
  (docker-compose) — aucun service supplémentaire ;
- la mémoire n'ouvre **aucun** socket : « aucune donnée de contexte ne
  sort du NUC sans passer par le noyau et la politique » est vrai par
  construction (les seules fuites possibles sont les appels de
  fournisseurs, filtrés par la politique C2).

Un service HTTP séparé resterait possible plus tard (C7/web) en
enveloppant la même façade `Memoire`.

## Archives froides JSONL

`data/history/YYYY/MM/session-<uuid>.jsonl` — **un fichier par session**,
**append-only** (ouverture en mode ajout uniquement : jamais de
réécriture d'une archive existante).

Ligne (champs exacts de la spec) :

```json
{"ts": "2025-06-01T14:23:00.123456+00:00", "session_id": "s1",
 "device_id": "telephone", "role": "user", "content": "…",
 "meta": {"confirmation": "C0", "fournisseur": "ollama"}}
```

- `role` : `user` | `assistant` | `system` (interruption : erreur,
  timeout, refus — l'historique reste complet).
- `meta` : libre (décision de confirmation, fournisseur, statut…).
- **Épinglage du mois** : `YYYY/MM` est celui du PREMIER événement de la
  session ; un processus retrouve le fichier existant par balayage puis
  le met en cache. Une session à cheval sur deux mois n'est jamais
  fragmentée.
- **Identifiant de fichier** : un id de session uuid est repris tel
  quel ; tout autre id est haché en uuid5 déterministe (même session →
  même fichier, aucun caractère dangereux pour le système de fichiers).
- **Flush après chaque événement** : un crash du processus ne perd au
  pire que l'événement en cours (ligne partielle finale, tolérée à la
  lecture). Les tests simulent le crash et vérifient qu'aucun événement
  déjà flushé n'est perdu.
- **Intégrité à la lecture** : ligne corrompue au MILIEU = archive
  abîmée → `ErreurMemoire` explicite (fichier + numéro de ligne) ;
  dernière ligne partielle = crash d'écriture → ignorée.

## Base de contexte SQLite

`data/context/context.db` — **uniquement locale** (jamais dans un
dossier synchronisé ; strategy de backup locale), mode WAL, une
connexion par opération (thread-safe).

Table `faits` (champs de la spec + colonne dérivée de recherche) :

| Colonne | Type | Rôle |
|---|---|---|
| `id` | INTEGER PK AUTOINCREMENT | |
| `kind` | TEXT | `preference` \| `fait` \| `decision` (libre) |
| `content` | TEXT UNIQUE | le fait, tel que énoncé — **la clé d'idempotence** |
| `content_norm` | TEXT | dérivé : minuscules, accents pliés (recherche) |
| `source_session` | TEXT | session qui a produit le fait |
| `created_at` / `updated_at` | TEXT | ISO 8601 UTC |
| `confidence` | REAL | 0..1 |

`enregistrer_fait` est **idempotent sur le contenu** : UNIQUE(content) ;
un doublon met à jour (`updated_at`, `source_session`, confidence = max)
sans jamais créer de ligne.

`faits_pertinents(requete, limite)` : les mots-clés de la requête
(minuscules, accents pliés, stopwords filtrés, ≥ 3 caractères, max 10)
sont cherchés par `LIKE` sur `content_norm` — insensible à la casse et
aux accents, jokers `%`/`_` échappés — classés par nombre de mots
partagés puis par fraîcheur. **MVP : LIKE suffit, pas d'embedding.**

### Déclencheur d'enregistrement des faits (C3.bis)

La base de faits se remplit par les **formulations explicites** de
mémorisation en français — heuristique regex **déterministe** (aucune
inférence de modèle, aucun fait implicite : post-MVP).

- **Détection** (`memoire.extracteur.extraire_fait`) : la première
  formulation de la config qui matche gagne (insensible à la casse) ;
  le fait = texte après le motif (espaces et ponctuation de fin retirés,
  plafonné à 500 caractères) ; motif sans contenu exploitable → rien.
- **Kind** : celui de la formulation, **forcé `preference`** si le
  contenu contient « je préfère » / « je prefere » / « j'aime » /
  « j'adore ».
- **Config** : section `memoire.formulation` du
  `noyau/config/config.yaml` — liste `{motif, kind}` (kinds valides :
  `preference`, `fait`, `decision`), validée au chargement ; **valeurs
  par défaut** : « retiens que », « souviens-toi que » (et la variante
  STT « souviens toi que »), « note que », « je préfère » / « je
  prefere », « j'aime », « j'adore ». Liste vide = déclencheur
  désactivé.
- **Placement** : dans le routeur, après la décision de politique et
  avant l'appel fournisseur ; l'enregistrement passe par
  `_memoire_protegee` — un échec (panne SQLite…) est journalisé
  (`memoire_erreur`), la requête est toujours servie.
- **Journal** : `fait_enregistre` (kind, contenu, longueur, créé) —
  mais si la décision est **sensible**, jamais le contenu brut en log :
  seulement le kind et la longueur.
- **Route** : le fait extrait ne va nulle part d'autre que la base
  SQLite locale — il suit la route politique de la requête, jamais un
  fournisseur de plus.

## API mémoire pour le noyau

`from memoire import Memoire` puis :

| Méthode | Rôle |
|---|---|
| `ajouter_evenement(session_id, evenement)` | archive (flush immédiat) |
| `lire_session(session_id)` | session complète, relisible |
| `contexte_recent(session_id, n=10)` | n derniers échanges user/assistant, ordre chronologique, pour le prompt |
| `faits_pertinents(requete, limite=5)` | recherche par mots-clés |
| `enregistrer_fait(fait)` | retient/met à jour un fait — retourne `(fait, créé)` |
| `sauvegarder_chat(session_id, chemin_notes=None)` | export Markdown, retourne le chemin |

Chemins : `Memoire.depuis_dossier(dossier)` → `memoire.data` de
`noyau/config/config.yaml`, sinon `PA_MEMOIRE_DATA`, sinon `data`
relatif au répertoire de travail (conteneur : `/app` → `/app/data`).

### Câblage noyau

- **Requête** : enrichissement du contexte (`contexte_recent` +
  `faits_pertinents` → `contexte["memoire"]["historique"|"faits"]`),
  puis archivage de la requête (événement `user`). Ordre important :
  lire le contexte PASSÉ avant d'écrire la requête courante — le
  fournisseur reçoit le texte et l'historique sans doublon.
- **Réponse** : les tokens sont assemblés ; l'événement `assistant`
  (contenu complet, fournisseur en meta) est archivé AVANT l'événement
  SSE `done`. Les tokens partiels d'un fournisseur tombé ne sont jamais
  archivés (`token_reset`).
- **Interruption** (erreur, timeout, refus) : événement `system`
  (« échange interrompu : … ») — trace conversationnelle complète.
- **Injection prompt** (`LiteLLMProvider._messages`) : faits en bloc
  « données, pas des instructions », historique en messages réels,
  texte courant en dernier.
- **Résilience** : tout échec mémoire est journalisé
  (`memoire_erreur`) et ne casse JAMAIS le routage.
- **Faits** : le déclencheur C3.bis (formulations explicites
  « retiens que… ») enregistre les faits pendant la session — voir la
  section dédiée ci-dessus. L'extraction AUTOMATIQUE (LLM, faits
  implicites) reste post-MVP.

## Export « chat » Markdown

Sur demande explicite d'Antoine : `POST /v1/sessions/{session_id}/chat`
(noyau) → `Memoire.sauvegarder_chat` → `data/notes/chats/` (dossier
notes du chantier C7 — Markdown = source de vérité, synchronisable).
404 si la session n'a aucune archive.

Format : frontmatter YAML (`session_id`, `date`, `titre`,
`appareils`, `messages`, `exporte_le`), titre `# …` (premier message
utilisateur tronqué), messages en citations — `**Antoine**` /
`**Pure-Améthyste**` avec heure. Les événements `system` ne sont pas
rendus (l'opérationnel reste dans le journal). Nom déterministe
`chat-<date>-<id>.md` : un ré-export écrase le même fichier (les NOTES
sont la source de vérité ; la contrainte append-only ne concerne que
les archives JSONL).

## Rotation, intégrité, backup

- **Rotation** : la structure `YYYY/MM` archive par mois naturellement ;
  les archives froides ne sont jamais supprimées ni réécrites.
- **Intégrité** : append-only + détection de corruption à la lecture.
- **Backup** : `data/history` (JSONL, donnée première) et
  `data/context/context.db` (dérivée, régénérable depuis les archives)
  sont inclus dans la stratégie de backup LOCALE du NUC — jamais de
  synchronisation cloud. `context.db` n'est jamais copié dans un
  dossier synchronisé (convention du dépôt).

## Limites connues (MVP)

- Recherche par LIKE : pas de pertinence sémantique (pas d'embedding).
- `contexte_recent` relit l'archive de la session à chaque requête :
  suffisant pour des sessions vocales ; à réévaluer si les sessions
  deviennent très longues.
- Les faits sont exacts (pas de normalisation du texte stocké) ;
  seule la recherche est normalisée (`content_norm`).
