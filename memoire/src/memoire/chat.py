"""Export « chat » Markdown (C3) : une session complète en Markdown
lisible, avec frontmatter YAML, dans `notes/chats/` (dossier notes du
chantier C7 — Markdown = source de vérité, synchronisable).

Format :

    ---
    session_id: …
    date: 2025-06-01
    titre: première requête (tronquée)
    appareils: [telephone, bureau]
    messages: 4
    exporte_le: 2025-06-01T14:23:00+00:00
    ---

    # Titre

    **Antoine** — 14:23

    > message utilisateur…

    **Pure-Améthyste** — 14:23

    > réponse…

Les événements `system` (erreurs, interruptions) ne sont pas rendus :
l'export est la conversation lue, l'opérationnel reste dans le journal.
"""

import re
from pathlib import Path

import yaml

from .schema import Evenement

NOM_DOSSIER = "chats"
LONGUEUR_TITRE = 60
NOM_UTILISATEUR = "Antoine"
NOM_ASSISTANT = "Pure-Améthyste"


def titre_de(evenements: list[Evenement]) -> str:
    """Titre lisible : premier message utilisateur (une ligne, tronqué)."""
    for evenement in evenements:
        if evenement.role == "user" and evenement.content.strip():
            premiere_ligne = evenement.content.strip().splitlines()[0]
            titre = re.sub(r"\s+", " ", premiere_ligne).strip()
            if len(titre) > LONGUEUR_TITRE:
                return titre[: LONGUEUR_TITRE - 1].rstrip() + "…"
            return titre
    return "Session"


def rendre_markdown(evenements: list[Evenement], session_id: str, exporte_le) -> str:
    """Rend le Markdown complet d'une session (frontmatter + messages)."""
    conversation = [e for e in evenements if e.role in ("user", "assistant") and e.content.strip()]
    titre = titre_de(evenements)
    appareils = sorted({e.device_id for e in conversation if e.device_id})
    date = evenements[0].ts.date().isoformat() if evenements else exporte_le.date().isoformat()

    frontmatter = {
        "session_id": session_id,
        "date": date,
        "titre": titre,
        "appareils": appareils,
        "messages": len(conversation),
        "exporte_le": exporte_le.isoformat(),
    }
    lignes = [
        "---",
        yaml.safe_dump(frontmatter, allow_unicode=True, sort_keys=False).strip(),
        "---",
        "",
        f"# {titre}",
        "",
    ]
    for evenement in conversation:
        auteur = NOM_UTILISATEUR if evenement.role == "user" else NOM_ASSISTANT
        lignes.append(f"**{auteur}** — {evenement.ts.strftime('%H:%M')}")
        lignes.append("")
        for morceau in evenement.content.strip().splitlines():
            lignes.append(f"> {morceau}" if morceau else ">")
        lignes.append("")
    return "\n".join(lignes).rstrip() + "\n"


def chemin_export(session_id: str, evenements: list[Evenement], exporte_le) -> Path:
    """Nom de fichier déterministe : chat-<date>-<id court>.md (un ré-export
    écrase le même fichier — les NOTES sont la source de vérité ; la
    contrainte append-only concerne les archives JSONL, pas les notes)."""
    date = evenements[0].ts.date().isoformat() if evenements else exporte_le.date().isoformat()
    ident = re.sub(r"[^A-Za-z0-9_-]", "", session_id)[:12] or "session"
    return Path(NOM_DOSSIER) / f"chat-{date}-{ident}.md"


def exporter(evenements: list[Evenement], session_id: str, chemin_notes: str | Path) -> Path:
    """Écrit l'export de la session dans `chemin_notes/chats/`. Retourne le
    chemin du fichier écrit. Les événements `system` sont écartés du
    rendu (voir module)."""
    from .schema import maintenant

    exporte_le = maintenant()
    chemin = Path(chemin_notes) / chemin_export(session_id, evenements, exporte_le)
    chemin.parent.mkdir(parents=True, exist_ok=True)
    chemin.write_text(
        rendre_markdown(evenements, session_id, exporte_le), encoding="utf-8"
    )
    return chemin
