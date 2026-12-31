# Monorepo et web Svelte : plan de réalisation

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task, inline. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** `server/` (données seules), `apps/web` (Svelte) et `apps/mobile-ios`, la page de suivi restant à la même adresse.

**Architecture:** Le service Python `feeder` expose une API JSON sur le réseau Docker. Un conteneur nginx sert l'application Svelte, transmet `/api/` au feeder et prend le port 4568.

**Tech Stack:** Python 3.14 (bibliothèque standard), Svelte 5.64.0, Vite 8.4.6, @sveltejs/vite-plugin-svelte 7.4.0, TypeScript 5.9 (pas 7 : `svelte-check` 4.8.2), Vitest 5.1.2, Docker Compose.

**Spec:** `docs/superpowers/specs/2026-12-31-monorepo-web-design.md`

## Global Constraints

- Branche `feat/slow-download`. Commits locaux, aucun push.
- Textes affichés en français, identiques à ceux de `git show c43d3f23:tools/suwayomi-feeder/page.py`.
- Images épinglées par empreinte, versions npm exactes (`package-lock.json` commité). Jamais `latest`.
  - `node:24-alpine@sha256:deb5d6677935319519001805859a80efb24b45a7e9e291f574809f3b938eba6f`
  - `nginxinc/nginx-unprivileged:1.29-alpine@sha256:0c79d56aee561a1d81c63f00eee5fb5fe29279560cdc55e91425133104c7fbe6`
  - Si une empreinte est refusée, la relire avec `docker buildx imagetools inspect`.
- Ports publiés sur `192.168.1.201` seulement. Aucun mot de passe dans Git, les logs ou la réponse ; jamais `cat .env` ni `docker compose config` sans `-q`.
- Aucune commande sur l'hôte Proxmox. Sur la VM : pas de `down`, `rm`, `prune` ni suppression de fichier sans accord.
- Sur le Mac : seuls les conteneurs et le réseau de test créés par la tâche 3 peuvent être arrêtés.
- Aucun changement de code Swift, ni dans la façon de télécharger.

## Review Focus

1. Le feeder est recréé pendant que le web tourne : la page doit repartir sans redémarrer le web (tâche 3, étape 7).
2. L'utilisateur tape dans les réglages pendant un rafraîchissement : sa saisie reste (tâche 3, étape 5).
3. Page ouverte pendant le démarrage du feeder : message, puis contenu et réglages sans recharger (tâche 3, test `next`).
4. Réponse 502 ou illisible : « Connexion perdue. », les dernières données restent (tâche 3, test `next`).
5. Aucune série suivie : « Aucune série suivie. », graphique à zéro sans division par zéro (tâche 2, `test_empty_library`).

---

### Task 1: Déplacer les fichiers

**Files:**
- Move: `Aidoku/`, `Aidoku.xcodeproj/`, `AidokuTests/`, `.swiftlint.yml` → `apps/mobile-ios/`
- Move: `tools/suwayomi-feeder/{feeder.py,page.py}` → `server/feeder/` ; `{add_account.py,test_feeder.py,README.md}` → `server/`
- Create: `apps/mobile-ios/.gitignore`
- Modify: `.gitignore`, `.github/workflows/nightly.yml`, `.github/workflows/lint.yml`, `server/test_feeder.py`, `README.md`

**Interfaces:**
- Produces: tests serveur lancés par `cd server && python3 -B -m unittest` ; `test_feeder.py` ajoute `server/feeder` à `sys.path` à partir de `__file__`.

- [ ] **Step 1:** `git mv` des fichiers ci-dessus (avec `git mv`, pour garder l'historique).
- [ ] **Step 2:** Mettre les blocs `# Xcode` et `# Xcode-Build-Server` du `.gitignore` racine dans `apps/mobile-ios/.gitignore` (leurs motifs contenant `/` sont liés au dossier du fichier). La racine garde `.DS_Store`, `build/`, `.zed`, et ajoute `__pycache__/`, `node_modules/`, `dist/`, `.env`, `*.env`.
- [ ] **Step 3:** `nightly.yml` : `defaults.run.working-directory: apps/mobile-ios` sur le job, et les deux `path:` de l'upload préfixés par `apps/mobile-ios/`. `lint.yml` : chemin du déclencheur `apps/mobile-ios/.swiftlint.yml`, et `working-directory: apps/mobile-ios` sur l'étape SwiftLint.
- [ ] **Step 4:** Ajouter l'insertion `sys.path` dans `test_feeder.py`, avant `import feeder`.
- [ ] **Step 5:** Ajouter à `README.md` une courte section donnant l'arborescence (`server/`, `apps/web`, `apps/mobile-ios`).
- [ ] **Step 6:** Vérifier le serveur : `cd server && python3 -B -m unittest` → 29 tests, `OK`.
- [ ] **Step 7:** Vérifier les règles Git : `git status --porcelain -uall | grep -c xcuserdata` → `0`.
- [ ] **Step 8:** Vérifier l'app :
  `cd apps/mobile-ios && xcodebuild test -project Aidoku.xcodeproj -scheme Aidoku -destination 'platform=iOS Simulator,name=iPhone 17' -only-testing:AidokuTests/SuwayomiSyncTests -skipPackagePluginValidation -skipMacroValidation` → `** TEST SUCCEEDED **`.
- [ ] **Step 9:** Commit `refactor: split the repository into server and apps`.

---

### Task 2: Le serveur devient une API

**Files:**
- Create: `server/feeder/api.py`
- Delete: `server/feeder/page.py` (dans Git seulement)
- Modify: `server/feeder/feeder.py` (import dans `main`, commentaires parlant de « page »), `server/test_feeder.py`

**Interfaces:**
- Consumes: `feeder.snapshot(...)`, `feeder.SETTINGS`, `check_settings`, `read_settings`, `Api.queue()`, `Api.cover()`.
- Produces:
  - `api.status(view: dict | None, queue: dict | None, settings: dict, now: float) -> dict`
  - `api.serve(board, api, user, password, settings_path, changed, port=8000)` (signature actuelle de `page.serve`)
  - Routes : `GET /api/status`, `POST /api/settings`, `GET /api/cover/{id}`, `GET /api/auth` (204) ; tout le reste 404. Toutes demandent l'identification (401 avec `WWW-Authenticate`).
  - Réponse de `/api/status` :

```
{"ready": false}                              # pas encore de vue
{"ready": true, "suwayomi": false}            # queue is None
{"ready": true, "suwayomi": true, "now": s, "updated": s,
 "state": {"code": "disk_full|forced|downloading|retry|daily_cap|held|done|next", "at": s|null},
 "totals": {"today_ok", "today_failed", "week_failed", "total_ok", "total_failed",
            "sent", "daily_cap", "pace", "used", "disk", "free", "min_free_gb"},
 "current": [Item], "forced": [Item],
 "upcoming": [{"manga", "title", "chapter", "more"}],      # groupé par série, "more" = autres chapitres
 "series": [{"id", "title", "downloaded", "total", "remaining",
             "held_until": s|null, "cause": {"chapter", "reason"}|null, "days_left": float|null}],
 "days": [{"date": "YYYY-MM-DD", "ok", "failed"}],
 "errors": [{"at", "manga": int|null, "title", "chapter", "reason"}],
 "settings": {nom: {"value", "min", "max"}}}
Item = {"manga", "title", "chapter", "progress": 0..1, "failed": bool}
```

  Règles : priorité de `state.code` = ordre ci-dessus, comme `status_line` ; `at` n'est rempli que pour `retry` (`not_before`), `held` (`max(min(held_until), not_before)`) et `next` (`not_before`). Dans `series`, `held_until` = `max(held_until, not_before)` si la série est retenue, sinon `null` ; `cause` = dernière erreur de cette série si retenue ; `days_left` = `null` si retenue ou complète. `chapter` est toujours une chaîne. `settings.value` vient du fichier enregistré, `totals` des réglages appliqués.

- [ ] **Step 1:** Dans `test_feeder.py`, remplacer les tests de page par des tests sur `api.status` et `api.serve`, avec les mêmes scénarios. Assertions principales :

```python
# queue = {10: item(10, 0.62), 99: item(99, 0)}
self.assertEqual(reply["state"]["code"], "forced")
self.assertEqual(reply["current"][0]["progress"], 0.62)
self.assertEqual(reply["forced"][0]["chapter"], "Chapter 99")
self.assertEqual(reply["totals"]["used"], 2 * 10**9)
self.assertEqual(reply["series"][0]["title"], "<b>Devil</b>")   # brut : le web échappe
self.assertEqual(api_module.status(view, None, settings, 1005), {"ready": True, "suwayomi": False})
# historique
self.assertEqual(reply["days"][-1]["ok"], 1)
self.assertEqual(reply["errors"][0]["reason"], "<boom>")
# série retenue, à 1100 après un échec à 1030
self.assertEqual(reply["state"], {"code": "retry", "at": 1630})
self.assertEqual(reply["series"][0]["held_until"], 1630)
self.assertEqual(reply["series"][0]["cause"]["reason"], "no CDN")
self.assertIsNone(reply["series"][0]["days_left"])
```

```python
def test_empty_library(self):
    state = feeder.new_state()
    view = feeder.snapshot(state, [], 1000, FREE)
    reply = api_module.status(view, {}, feeder.with_defaults({}), 1000)
    self.assertEqual(reply["state"], {"code": "done", "at": None})
    self.assertEqual(reply["series"], [])
    self.assertEqual(len(reply["days"]), 7)
```

  Le test HTTP garde les cas 401, 415, 400 et l'enregistrement, sur les chemins `/api/...`, et ajoute : `GET /api/status` sans vue → `{"ready": false}` ; `GET /api/auth` → 204 ; `GET /` → 404.

- [ ] **Step 2:** `cd server && python3 -B -m unittest` → échec `No module named 'api'`.
- [ ] **Step 3:** Écrire `api.py` (reprendre de `page.py` le serveur HTTP, `status_line`, le calcul des jours restants et du rythme, sans aucun HTML), pointer `feeder.main` dessus, supprimer `page.py` avec `git rm`.
- [ ] **Step 4:** `python3 -B -m unittest` → `OK` ; `grep -rn "<div\|<html\|page\.py" server --include='*.py'` → rien.
- [ ] **Step 5:** Commit `refactor: serve the feeder status as JSON`.

---

### Task 3: L'application web

**Files:**
- Create: `apps/web/{package.json,package-lock.json,vite.config.ts,svelte.config.js,tsconfig.json,index.html,Dockerfile,.dockerignore,nginx.conf}`
- Create: `apps/web/src/{main.ts,app.css,App.svelte}`
- Create: `apps/web/src/lib/{types.ts,format.ts,poll.ts,Tiles.svelte,Queue.svelte,Series.svelte,Days.svelte,Errors.svelte,Settings.svelte}`
- Test: `apps/web/src/lib/{format.test.ts,poll.test.ts}`

**Interfaces:**
- Consumes: les routes et le JSON de la tâche 2.
- Produces: scripts npm `dev`, `build`, `test` (`vitest run`), `check` (`svelte-check`) ; image écoutant sur 8080.
  - `types.ts` : `Status`, union fidèle au JSON ci-dessus.
  - `format.ts` : `size(bytes: number): string`, `moment(at: number, now: number): string`, `stateLine(state, now): {colour: 'good'|'warn'|'bad'|'blue', text: string}`
  - `poll.ts` : `next(previous: View, reply: Status | null): View`, avec `View = {status: Status | null, offline: boolean}` ; `reply === null` = échec de lecture.

- [ ] **Step 1:** Créer le squelette npm, puis les tests :

```ts
expect(size(512_000_000)).toBe('512 Mo')
expect(size(2_000_000_000)).toBe('2,0 Go')
const now = new Date(2026, 11, 31, 12, 0).getTime() / 1000
expect(moment(now + 540, now)).toBe("aujourd'hui à 12:09 (dans 10 min)")
expect(moment(now + 86400, now)).toBe('demain à 12:00 (dans 24 h 01 min)')
expect(stateLine({code: 'done', at: null}, now)).toEqual({colour: 'good', text: 'Tout est téléchargé'})
expect(stateLine({code: 'next', at: now + 75}, now).text).toBe('Prochain dans 1 min 15 s')
expect(stateLine({code: 'disk_full', at: null}, now).colour).toBe('bad')
```

```ts
const data = {ready: true, suwayomi: false} as Status
expect(next({status: null, offline: false}, {ready: false}).status).toEqual({ready: false})
expect(next({status: {ready: false}, offline: false}, data).status).toBe(data)
expect(next({status: data, offline: false}, null)).toEqual({status: data, offline: true})
expect(next({status: data, offline: true}, data).offline).toBe(false)
```

- [ ] **Step 2:** `cd apps/web && npm test` → échec, modules absents.
- [ ] **Step 3:** Écrire `format.ts` et `poll.ts` (mêmes règles d'arrondi que `moment` et `size` dans `page.py`). `npm test` → tout passe.
- [ ] **Step 4:** Écrire `App.svelte` et les composants : mêmes blocs, ordre, textes et CSS que `page.py`. Lecture de `/api/status` avec `AbortSignal.timeout(15000)`, puis nouvelle lecture 3 s après la réponse ; une réponse non 2xx ou illisible donne `next(view, null)`. Aucun `location.reload`, aucun `{@html}`, les listes `{#each}` ont une clé.
- [ ] **Step 5:** `Settings.svelte` : la saisie est copiée depuis `settings.*.value` à la création du composant seulement, pour qu'un rafraîchissement ne l'écrase pas. Envoi en `POST /api/settings`, messages « ✓ Enregistré », « ✕ Valeur refusée », « ✕ Pas enregistré ».
- [ ] **Step 6:** `Dockerfile` en deux étapes (`npm ci && npm run build`, puis nginx). `nginx.conf`, avec résolution du nom à chaque fois pour suivre un feeder recréé :

```nginx
server {
    listen 8080;
    root /usr/share/nginx/html;
    resolver 127.0.0.11 valid=10s;
    set $feeder http://feeder:8000;
    auth_request /_auth;

    location = /_auth {
        internal;
        auth_request off;
        proxy_pass $feeder/api/auth;
        proxy_pass_request_body off;
        proxy_set_header Content-Length "";
    }
    location /api/ { auth_request off; proxy_pass $feeder; }
    location / { add_header Cache-Control no-cache; try_files $uri /index.html; }
}
```

- [ ] **Step 7:** `npm run check && npm test && npm run build`, sans erreur. Puis essai local : réseau Docker `bd-test`, un conteneur `--rm` nommé `feeder` (image Python de `server/compose.yaml`, script dans le dossier scratchpad appelant `api.serve` avec une vue d'exemple et le compte `me`/`secret`), un conteneur web `--rm` sur `127.0.0.1:4599`. Attendu :
  - `curl -s -o /dev/null -w '%{http_code}' http://127.0.0.1:4599/` → `401`, avec l'en-tête `WWW-Authenticate` ;
  - avec `-u me:secret` : `/` → 200, `/api/status` → `"ready": true` ;
  - après avoir recréé le conteneur `feeder` seul, `/api/status` répond 200 en moins de 20 s.
  Ensuite arrêter ces deux conteneurs et retirer le réseau `bd-test`.
- [ ] **Step 8:** Commit `feat: add the Svelte status page`.

---

### Task 4: Compose et déploiement

**Files:**
- Create: `server/compose.yaml`
- Modify: `server/README.md`

**Interfaces:**
- Consumes: l'image de la tâche 3, `api.py` de la tâche 2.
- Produces: services `suwayomi`, `feeder`, `web`.

- [ ] **Step 1:** Copier `~/stacks/suwayomi/compose.yaml` de la VM (il ne contient que des `${VAR}`) dans `server/compose.yaml`. Seuls changements : retirer `ports` de `feeder` ; ajouter `web` avec `build: ${WEB_DIR:-./web}`, `restart: unless-stopped`, `depends_on: [feeder]`, `ports: ["192.168.1.201:4568:8080"]`.
- [ ] **Step 2:** `server/README.md` : secrets attendus (noms seulement), test, et déploiement :

```sh
scp server/compose.yaml bamboo-docker:stacks/suwayomi/
scp server/feeder/*.py bamboo-docker:stacks/suwayomi/feeder/
scp server/add_account.py bamboo-docker:stacks/suwayomi/
git archive HEAD apps/web | ssh bamboo-docker 'mkdir -p stacks/suwayomi/web && tar -x -C stacks/suwayomi/web --strip-components=2'
ssh bamboo-docker 'cd stacks/suwayomi && docker compose up -d --build'
```

- [ ] **Step 3:** Commit `feat: run the web page as its own service`.
- [ ] **Step 4:** Sur la VM, sauvegarder : copier `compose.yaml` et `feeder-state/` vers `~/backups/suwayomi/2026-12-31/`. Noter `total_ok` de `state.json`.
- [ ] **Step 5:** Lancer les quatre commandes de copie, puis `docker compose config -q` et `docker compose build web`.
- [ ] **Step 6:** `docker compose up -d --dry-run` : seuls `feeder` et `web` doivent être créés ou recréés. Si `suwayomi` apparaît, s'arrêter et comparer les fichiers. Sinon `docker compose up -d`.
- [ ] **Step 7:** Vérifier : `docker compose ps` sans redémarrage en boucle ; `logs` de `feeder` et `web` sans erreur ; depuis le Mac, `http://192.168.1.201:4568/` → 401 ; avec l'identifiant lu sur la VM sans l'afficher, `/api/status` → `"suwayomi": true` et `total_ok` au moins égal à la valeur notée ; enregistrer les réglages actuels sans les changer → 200.
- [ ] **Step 8:** Mettre à jour la ligne `suwayomi` de `~/stacks/INVENTORY.md`.
- [ ] **Step 9:** Demander à l'utilisateur d'ouvrir la page, et son accord pour supprimer l'ancien `feeder/page.py` sur la VM.

---

## Fin

Une relecture finale de la branche par un sous-agent **opus** (le changement touche l'authentification), selon les instructions de l'utilisateur.
