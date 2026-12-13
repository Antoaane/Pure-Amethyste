# Convention de journalisation

**Règle du socle (C0.bis) : chaque service de Pure-Améthyste émet du JSON
sur stdout, une ligne JSON par événement.** Pas de format libre, pas de
logs colorés à l'intérieur des lignes (uvicorn/docker s'occupent du reste).

Le noyau (C1.bis) applique déjà cette convention via
`noyau/src/noyau/journal.py` — c'est le pattern de référence à répliquer
pour C3 (mémoire), C4 (vocal) et C7 (notes).

## Contrat d'une ligne

```json
{"evenement": "requete_terminee", "ts": "2026-12-13T12:00:00+00:00", "session_id": "s1", "statut": "done", "fournisseur": "ollama", "duree_ms": 812.3}
```

Champs obligatoires :

- `evenement` : nom court en `snake_case` (`requete_recue`, `decision`,
  `fournisseur_choisi`, `panne_fournisseur`, `confirmation_demandee`,
  `requete_terminee`, …) ;
- `ts` : ISO 8601 UTC (`datetime.now(timezone.utc).isoformat()`).

Champs recommandés quand ils ont du sens : `session_id`, `statut`,
`duree_ms`, `fournisseur`, `raison`.

Règles de contenu :

- **Jamais de texte de requête ni de donnée personnelle dans les logs** :
  on journalise des classes (D/A/T), des longueurs (`caracteres`), des
  identifiants — pas des contenus.
- Une requête aboutit toujours à une ligne terminale
  (`requete_terminee` ou équivalent) avec statut, pour que chaque flux
  soit mesurable de bout en bout.

## Pattern de référence (journal.py)

Chaque service Python copie ce module (~40 lignes, stdlib uniquement) :
`configurer()` branche un handler stdout idempotent au démarrage,
`evenement(nom, **champs)` émet la ligne JSON. Quand le deuxième service
Python arrive (C4), on évaluera l'extraction en paquet partagé — pas avant.

## Pourquoi

- Le retour d'expérience du routeur (arbitrage Qwen3 4B vs autre) se fera
  sur ces lignes : `decision` + `fournisseur_choisi` + `duree_ms`.
- `docker logs` et `docker compose logs` agrègent proprement des lignes
  JSON ; pas besoin d'agent de log pour le MVP.

## Exploitation rapide

```bash
docker compose logs noyau | tail -n 50        # dernières lignes brutes
docker compose logs noyau | grep requete_terminee | tail -n 20 | jq .
```
