# Convention git Pure-Améthyste

Projet solo : les revues de code ne sont pas des validations humaines —
**la CI est le gardien** (ruff + pytest, job `noyau`). Elle doit être verte
avant toute fusion. `main` est protégé par cette exigence (voir plus bas).

## Les six règles

1. **Une branche par chantier**, nommée `vibe/<chantier>-<slug court>`
   (ex. `vibe/c2-politique`), toujours créée depuis un `main` à jour :
   `git checkout main && git pull && git checkout -b vibe/<chantier>-<slug>`.
2. **Une PR par chantier vers `main`** ; la CI (ruff + pytest) doit être
   verte avant fusion. Sans validation humaine, la PR sert de journal de
   chantier (résumé, lien vers le chantier, résultats de vérification).
3. **Jamais de commit direct sur `main`** ; **jamais de force-push** sur
   des branches partagées ; **jamais de secret** (clé, token, mot de
   passe) dans le code ou l'historique — voir la vérification anti-secret.
4. **Messages de commit préfixés par le chantier** :
   `c2(politique): compilateur dual des règles`.
   Hors chantier applicatif (docs, CI), un préfixe de type suffit :
   `docs(git): convention du dépôt`.
5. **Fusion en `--no-ff`** avec message `merge: <chantier> — <résumé>`,
   puis **tag annoté** `chantier/<nom>` sur le commit de fusion (résumé
   d'une ligne en message), puis suppression de la branche.
6. **Les branches sont éphémères** : supprimées (distante et locale) dès
   la fusion terminée. Après fusion, il ne reste que `main` et les tags.

## Cycle de vie d'un chantier

```bash
# 1. branche depuis un main à jour
git checkout main && git pull
git checkout -b vibe/c2-politique
# 2. travail, commits préfixés, push
git push -u origin vibe/c2-politique
# 3. PR vers main, CI verte
# 4. fusion --no-ff
git checkout main && git merge --no-ff vibe/c2-politique \
  -m "merge: C2 — moteur de politique (YAML versionné)"
git tag -a chantier/c2 -m "C2 — compilateur dual des règles, gardes strict" <sha-du-merge>
git push origin main && git push origin chantier/c2
# 5. nettoyage
git branch -d vibe/c2-politique
git push origin --delete vibe/c2-politique
```

## Protection de `main`

`main` est protégé : fusion interdite tant que la CI n'est pas verte
(job `noyau` du workflow « CI »). Pas de revue obligatoire (projet solo) ;
l'administrateur (Antoine) garde un override. Cette protection est posée
via l'API GitHub (`branches/main/protection`, `required_status_checks`).

## Tags de chantiers

Un tag annoté `chantier/<nom>` par chantier fusionné, sur le commit de
fusion. Tags rétroactifs posés lors de la mise au point initiale :
`chantier/c1`, `chantier/c1bis`, `chantier/c0bis`.

## Vérification anti-secret (avant fusion)

Aucun secret ne doit jamais figurer dans le code ou l'historique :
`.env` est ignoré par git, `.env.example` ne contient que des noms de
variables. Vérification de l'historique complet avant chaque fusion :

```bash
git log --all --oneline -- .env   # doit être vide : .env jamais commité
git log -p --all | grep -nEi "(api_key|token|secret|password)" \
  | grep -vE "(api_key_env|:\$\{|\$\{[A-Z_]+(:-)?\}|=$|key_absente)"
# toute ligne restante doit être un nom de variable, jamais une valeur
```
