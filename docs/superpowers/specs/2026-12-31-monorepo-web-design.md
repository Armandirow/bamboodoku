# Réorganisation du dépôt et interface web : conception

## Intention
Ranger le dépôt par rôle (un serveur, des applications) et sortir l'affichage du serveur pour en faire une vraie application web à nous.

## Objectifs
- `server/` ne renvoie que des données, sans HTML.
- `apps/web` remplace la page de suivi actuelle, avec les mêmes informations et les mêmes réglages.
- `apps/mobile-ios` contient l'app actuelle, qui se compile comme avant.
- L'arbre permet d'ajouter `apps/mobile-android` plus tard.

## Non inclus
- Le fork Android de Mihon : chantier séparé, aucun dossier vide d'ici là.
- Un lecteur web : la lecture reste dans l'interface de Suwayomi.
- Une nouvelle apparence ou de nouvelles fonctions sur la page.
- Un changement dans la façon de télécharger (rythme, pauses, comptes).
- Un accès depuis Internet.

## À éviter
- Perdre l'état du téléchargeur (`feeder-state/`) ou les fichiers téléchargés.
- Casser la compilation de l'app iOS.
- Une page qui se recharge en boucle ou qui clignote.

## Approches
- **A. React + TypeScript.** Tient la route avec un lecteur, même outil que l'interface de Suwayomi ; outils et construction nécessaires.
- **B. Svelte (choisie).** Code plus court, page plus légère ; moins d'exemples à reprendre.
- **C. HTML et JavaScript simples.** Le plus rapide ; à réécrire le jour d'un lecteur.

## Arborescence
```
server/
  compose.yaml        copie de celui du serveur, sans mot de passe
  feeder/             feeder.py, api.py (remplace page.py)
  add_account.py
  test_feeder.py
  README.md
apps/
  web/                Svelte, Dockerfile, configuration nginx
  mobile-ios/         Aidoku/, Aidoku.xcodeproj/, AidokuTests/, .swiftlint.yml, .gitignore
docs/  .github/  LICENSE  README.md
```

## Serveur
- `GET /api/status` : tout ce que la page affiche, en JSON. Le serveur garde les calculs (état en cours et sa priorité, heure de reprise, cause, jours restants, rythme) ; le web ne fait que les mettre en mots. Les heures sont envoyées en secondes depuis 1970.
- `POST /api/settings` : comme aujourd'hui, `Content-Type: application/json` obligatoire, valeurs vérifiées. La réponse de `status` donne les valeurs et leurs bornes.
- `GET /api/cover/{id}` : les couvertures.
- `GET /api/auth` : 204 ou 401, pour le serveur web.
- Toutes les routes demandent l'identifiant du compte principal Suwayomi (authentification basique, comme aujourd'hui).
- Le service `feeder` ne publie plus de port : seul le service web le joint.

## Web
- Svelte et TypeScript, construits avec Vite en une page unique. Versions épinglées.
- En français, clair et sombre, mêmes blocs qu'aujourd'hui.
- Interroge `/api/status` toutes les 3 secondes et ne redessine que ce qui change. Affiche « Connexion perdue », « Suwayomi ne répond pas » et « Démarrage en cours ».
- Servi par un conteneur nginx sans privilèges, construit sur le serveur, image épinglée. nginx transmet `/api/` au téléchargeur et vérifie l'identifiant (`auth_request`) avant de servir la page, pour que le navigateur le demande à l'ouverture.

## App iOS et GitHub
- Déplacement avec `git mv`, sans changer le code.
- Les règles Xcode du `.gitignore` sont liées à la racine : elles vont dans `apps/mobile-ios/.gitignore`.
- `nightly.yml` et `lint.yml` travaillent depuis `apps/mobile-ios`.
- Coût accepté : reprendre les mises à jour d'Aidoku donnera plus de conflits.

## Déploiement
1. Sauvegarder `compose.yaml` sur le serveur.
2. Copier `server/` et `apps/web` (dans `web/`) vers `~/stacks/suwayomi/`, construire l'image web.
3. `docker compose up -d` : le web prend l'adresse `192.168.1.201:4568`. Suwayomi n'est pas modifié.
4. Vérifier depuis le Mac, puis mettre à jour `INVENTORY.md`.

Supprimer l'ancien `page.py` sur le serveur se fera seulement avec ton accord. Retour en arrière : remettre l'ancien `compose.yaml`.

## Ordre des travaux
1. Commiter le travail en cours (synchro et téléchargeur), pour que le déplacement soit un commit à part.
2. Déplacer les fichiers et vérifier la compilation iOS et les tests.
3. Transformer la page en API.
4. Construire le web, puis déployer.

## Terminé quand
- L'app iOS se compile et ses tests de synchro passent depuis `apps/mobile-ios`.
- Les tests du serveur passent, et il ne contient plus de HTML.
- `http://192.168.1.201:4568` affiche la nouvelle page, demande l'identifiant, se met à jour seule et enregistre un réglage.
- Le téléchargement reprend là où il en était.

## Laissé à la réalisation
Découpage en composants, forme exacte du JSON, outils de test du web.
