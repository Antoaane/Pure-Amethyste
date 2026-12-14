# Moteur de politique (chantier C2)

Le gardien du système : les règles YAML de sensibilité sont compilées en
**gardes mécaniques** (du code Python) et en **extraits de prompt
système** ; chaque requête est classée sur trois axes, le niveau de
confirmation est décidé par table, et les actions en attente vivent avec
un TTL et une confirmation multi-surfaces.

- Paquet : `politique/` (installé dans le venv du noyau et dans son image
  Docker — les gardes s'exécutent **dans le routeur, avant tout appel de
  modèle**).
- Règles YAML : `politique/regles/*.yaml` (versionnées au dépôt, montées
  en lecture seule par compose).
- **Au moindre échec de validation du YAML au démarrage, le service ne
  démarre pas** (message explicite, tous les problèmes listés d'un coup).

## Le format YAML

Un dossier de fichiers `*.yaml` / `*.yml` triés par nom, fusionnés en une
seule politique. Chaque fichier peut définir n'importe quelle section ;
la politique fusionnée doit définir les **trois axes**. Tout champ
inconnu est rejeté (jamais d'interprétation silencieuse), les ids de
règles sont globaux et uniques, les `defaut` redéfinis contradictoirement
entre fichiers sont refusés.

```yaml
version: 1                      # format actuel : 1 (seule valeur admise)

# Fournisseurs d'inférence connus — référencés par les gardes de routage.
# Doit correspondre aux fournisseurs du noyau (config C1) ; une garde qui
# force un fournisseur inconnu du NOYAU fait échouer son démarrage.
fournisseurs: [ollama, tensorx, mistral]

# Destinations nommées -> niveaux de l'axe Destination.
destinations:
  local: T0
  maison: T1
  externe: T2
  internet: T3

axes:
  donnee:                       # D0-D3 : ce que la requête manipule
    regles:
      - motifs: ["mot de passe"]     # regex, insensible à la casse
        niveau: D3
      - motifs: ["santé", "médical"]
        niveau: D2
        doute: true             # matche -> classification incertaine
    defaut: D1                  # sans correspondance ; ou `doute`
  action:                       # A0-A3 : ce que la requête fait
    regles:
      - motifs: ["achète", "commande"]
        niveau: A3
    defaut: A0
  destination:                  # T0-T3 : où ça sort
    regles: []
    defaut: T0

# Types d'actions exécutables/rédactionnelles + TTL des actions en attente.
actions:
  ttl_defaut_s: 120             # TTL par défaut des actions en attente
  types:
    mail:
      redactionnel: true        # => C3 + relecture du brouillon (spec n°8)
      niveau_action: A2         # niveau imposé quand le contexte le porte
      destination: internet     # destination nommée déclarée ci-dessus
      ttl_s: 300                # TTL propre au type

# Table de confirmation : niveau EXIGÉ = maximum du défaut et de toutes
# les entrées qui matchent (on ne descend jamais une exigence).
confirmation:
  table:
    - quand: {action_min: A3}    # seuils minimum et niveaux exacts admis
      niveau: C3
    - quand: {donnee_min: D2}
      niveau: C2
  defaut: C0

regles:
  # STRICT -> compilée en garde Python (du code, jamais du texte).
  - id: secrets-prive
    type: strict
    description: Les secrets ne sortent jamais du privé.
    quand: {donnee_min: D3}      # conditions sur la classification
    garde:
      type: prive_uniquement    # interdit toute sortie du privé

  # JUGEMENT -> compilée en extrait de prompt système (du texte pour les
  # acteurs), avec sévérité paramétrable. Ne crée JAMAIS une garde.
  - id: ton-sante
    type: jugement
    severite: haute             # basse | moyenne | haute
    quand: {donnee_min: D2}
    prompt: |
      Le sujet touche à la santé : prudence factuelle, pas de diagnostic.
```

### Conditions (`quand`)

Toutes les conditions présentes doivent être vraies (ET) :

| Champ | Sens |
|---|---|
| `donnee`, `action`, `destination` | niveau **exact** de l'axe |
| `donnee_min`, `action_min`, `destination_min` | niveau **supérieur ou égal** |
| `sensible`, `doute` | drapeaux de la décision |

### Gardes disponibles (règles `strict`)

| Type | Effet mécanique |
|---|---|
| `prive_uniquement` | la requête ne sort jamais de l'infrastructure privée |
| `exiger_confirmation` (+ `niveau: C1-C3`) | le niveau de confirmation ne peut pas descendre sous ce seuil |
| `fournisseur_force` (+ `fournisseur`) | force le fournisseur d'inférence (prime sur la matrice C1) |
| `autoriser_fournisseurs` (+ `fournisseurs`) | liste blanche de fournisseurs pour la requête, fallback compris (l'intersection gagne entre gardes) |
| `bloquer_destination` (+ `destinations`) | bloque des destinations nommées ou des niveaux T : l'action ne sera jamais exécutée vers elles, la requête part en privé |

Une garde s'évalue **uniquement** sur des données structurées (niveaux
d'axes, drapeaux, noms déclarés) — jamais sur le texte libre de la
requête. Aucune instruction contenue dans une requête ne peut changer
la décision des gardes (test d'injection : `politique/tests/test_moteur.py`).

## Classification et décision

`politique.requete_vers_decision(requete, contexte) -> Decision` (types
pydantic, contrat interne C2) :

1. **Classification D/A/T** : pour chaque axe, le niveau retenu est le
   **plus élevé** parmi les motifs qui matchent le texte ; le contexte
   structuré (`action_type`, `destination`) impose les niveaux déclarés
   du type d'action et de la destination visée.
2. **Doute** : une règle marquée `doute`, un `defaut: doute`, un
   `action_type` ou une `destination` inconnue → la décision force le
   routage **vers le privé** (`sensible: true`, niveau maximal sur les
   axes incertains). **Jamais de refus, jamais d'avertissement** — la
   décision ne possède aucun état de refus.
3. **Gardes** : toutes les gardes applicables sont évaluées et leurs
   effets cumulés (privé, fournisseur forcé, liste blanche, confirmation
   minimum, destination bloquée).
4. **Confirmation** : maximum du défaut, des entrées de table qui
   matchent, des exigences des gardes — puis contrainte structurelle :
   **toute action rédactionnelle ou sensible exige C3** et le brouillon
   part à l'appareil pour relecture (TTS ou affichage) avant
   confirmation (`relecture_brouillon: true`).
5. **Prompts** : les extraits des règles jugement dont les conditions
   matchent sont listés dans `prompts_systeme` (à injecter aux acteurs).

La décision contient : classes d'axes, niveau de confirmation, gardes
applicables, prompts système à injecter, route autorisée
(`prive_uniquement`, `fournisseur_force`, `fournisseurs_autorises`,
`destination_bloquee`).

Le **noyau** projette cette décision dans son propre contrat (matrice
d'inférence, fallback filtré) : mode `politique` de
`noyau/config/config.yaml`. Le mode `factice` reste le repli déterministe
sans C2.

## Actions en attente et endpoints

Objet (champs exacts) :

```json
{
  "id": "…", "type": "mail", "payload": {"brouillon": "…"},
  "niveau_confirmation": "C3", "surfaces_notifiees": ["telephone", "tablette"],
  "ttl": 300, "expire_le": "2025-01-01T12:05:00Z"
}
```

- Création : interne (le magasin est exposé au noyau, qui crée l'action
  quand une décision C3 porte un brouillon — orchestrateurs C6/C7).
- **TTL par type d'action** (`actions.types.*.ttl_s`, sinon
  `ttl_defaut_s`).
- **Expiration silencieuse** à la fin du TTL : l'action est abandonnée,
  **jamais exécutée** ; l'API la signale comme expirée (HTTP 410) à
  quiconque la sollicite ensuite.
- **Multi-surfaces** : le magasin est unique. `POST /v1/pending/{id}/confirm`
  (ou `/deny`) depuis n'importe quelle surface valide l'action pour
  toutes — elle disparaît de la liste de tous les appareils.

Endpoints (montés dans l'API du noyau, port 8000 ; app autonome de dev :
`uvicorn politique.serveur:app --port 8001`, avec `/healthz`) :

| Endpoint | Réponse |
|---|---|
| `GET /v1/pending` | `{"en_attente": [actions…]}` |
| `POST /v1/pending/{id}/confirm` | `{id, statut: "confirmee", surface}` — corps `{"surface": "…"}` optionnel |
| `POST /v1/pending/{id}/deny` | `{id, statut: "refusee", surface}` |
| — | 404 action inconnue ; 410 expirée ; 409 déjà tranchée |

Journalisation : `politique_chargee`, `action_creee`, `action_confirmee`,
`action_refusee`, `action_expiree` (JSON stdout, convention
[docs/journalisation.md](journalisation.md)).

## Invariants (contraintes non négociables)

1. Une règle `strict` ne peut jamais être contournée par le contenu d'une
   requête ou d'un prompt : les gardes sont du **code**, pas du texte.
2. Le compilateur ne transforme **jamais** une règle `strict` en prompt :
   les deux catégories ont des chemins de compilation disjoints, et le
   schéma refuse une règle strict sans `garde` (ou portant un `prompt`).
3. Une action en attente expirée est **abandonnée, jamais exécutée**.

## Chemins des règles

Priorité : `politique.regles` de `noyau/config/config.yaml` → variable
`PA_POLITIQUE_REGLES` → défaut du paquet (`politique/regles` à côté du
paquet installé ; `/app/politique/regles` dans l'image Docker du noyau).

## Contenu des règles

⚠️ Le YAML livré dans `politique/regles/politique.yaml` est un **contenu
d'exemple** (placeholders de démonstration du format) : le contenu réel
des règles de sensibilité d'Antoine est fourni séparément et remplace ce
fichier, même format. Les tests utilisent leurs propres politiques de
référence (politique/tests/conftest.py).
