# Architecture Pure-Améthyste (socle C0)

## Flux d'une requête vocale

1. App Android (C6) détecte le wake word « Pure-Améthyste » (C5, ONNX embarqué).
2. L'audio est transcrit par STT Parakeet TDT 0.6B v3 local sur le NUC (C4).
3. Le texte transcrit + contexte est envoyé au noyau (C1) : `POST /v1/requests` (SSE).
4. Le moteur de politique (C2, paquet `politique` embarqué dans le noyau) rend `politique(requête, contexte) -> décision` : classe D/A/T, niveau de confirmation C0-C3, gardes applicables, prompts système. Au doute : routage privé, jamais de refus.
5. La matrice d'inférence (C1) mappe la décision vers un fournisseur : `ollama/qwen3-4b`, `tensorx/<modele>`, `mistral/<modele>`.
6. En cas de panne fournisseur : `pending_confirmation` (type `fallback_bascule`), bascule seulement après confirmation d'Antoine.
7. La réponse est streamée en SSE (`token`, `pending_confirmation`, `done`, `error`).
8. Actions en attente (C2) : toute action rédactionnelle ou sensible exige C3 — le brouillon part à l'appareil (TTS ou affichage), confirmé/refusé depuis n'importe quelle surface via `POST /v1/pending/{id}/confirm|deny` (une action confirmée d'une surface est validée pour toutes ; à la fin du TTL, abandon silencieux, jamais exécutée).
9. Mémoire (C3, paquet `memoire` importé par le noyau) : chaque requête et réponse est archivée en JSONL append-only (data/history, flush par événement) ; la base de faits SQLite locale (data/context) alimente l'enrichissement du prompt (faits pertinents + derniers échanges) ; export « chat » Markdown sur demande (`POST /v1/sessions/{id}/chat`, dossier notes/chats) — [docs/memoire.md](memoire.md).

## Règles générales de stockage

- Markdown = source de vérité pour tout dossier synchronisé vers Proton Drive.
- Jamais de base binaire (SQLite) dans un dossier synchronisé : index locaux dérivés uniquement.
- JSONL append-only pour les archives froides.

## Sécurité

- Les gardes « strict » de la politique s'exécutent dans le noyau avant
  tout appel de modèle : elles sont du **code** (paquet `politique`, C2),
  jamais du texte — aucune instruction dans une requête ne peut les
  contourner. Le YAML de sensibilité est validé au démarrage : invalide =
  service ne démarre pas ([docs/politique.md](politique.md)).
- Le texte tiers est une donnée délimitée, jamais une instruction.
- Accès distant : Tailscale + barrière d'authentification ; aucun port ouvert sur Internet.
  La barrière d'auth (token d'appairage par appareil sur l'API du noyau) est
  livrée en C6 avec le client Android — décision explicite du chantier C1.bis.
  Jusqu'à C6, le noyau n'écoute que sur le réseau Tailscale.
- Mode supervisé pour les actions A3 (dépenses, contrôle PC).
