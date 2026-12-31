# Mihon avec synchro Suwayomi complète : conception

## Intention
Avoir sur Android la même synchro de lecture avec Suwayomi que sur l'iPhone, sans rien changer d'autre à Mihon.

## Objectifs
- Ce qui est lu sur le serveur ou l'iPhone apparaît sur Android sans action.
- Remettre un chapitre en « non lu » se propage dans les deux sens.
- La page en cours d'un chapitre commencé se retrouve d'un appareil à l'autre.
- Un changement fait hors connexion part quand le serveur redevient joignable.

## Non inclus
- L'épinglage, le téléchargement lent et les règles de téléchargement de l'app iOS.
- La synchro de la bibliothèque, des catégories ou de l'historique.
- Les autres services de suivi.
- Une modification de Suwayomi ou de son extension Android.

## À éviter
- Qu'une première synchro fasse repasser en « non lu » des chapitres déjà lus.
- Qu'une valeur ancienne du serveur écrase une lecture faite sur le téléphone et pas encore envoyée.
- Qu'un serveur éteint bloque la lecture ou affiche des erreurs en boucle.

## Contraintes
- Mihon a déjà un suivi Suwayomi : il envoie les chapitres terminés, et ne relit le serveur qu'à certaines actions. Il marque lus tous les chapitres précédents, ce qui annulerait un « non lu » : notre synchro le remplace.
- L'extension identifie une série par son numéro sur le serveur et garde aussi celui de chaque chapitre.
- Le dépôt est public : la clé de signature et les identifiants restent hors de Git.
- Mihon est sous Apache 2.0 : son fichier de licence reste dans son dossier.

## Approches
- **A. Mihon tel quel.** Rien à maintenir ; la lecture faite ailleurs n'arrive pas seule.
- **B. Petit fork (choisie).** Même synchro que sur l'iPhone ; mises à jour de Mihon à reprendre et APK à installer soi-même.

## Comportement
- Récupération : à l'ouverture de l'app ou à son retour au premier plan, à l'ouverture d'une série et pendant la mise à jour de la bibliothèque.
- Envoi : chapitre terminé (déjà là), chapitre marqué lu ou non lu à la main, page en cours. Aussi en quittant l'app.
- Conflit : le changement le plus récent gagne. Un « non lu » du serveur ne s'applique que s'il est plus récent que la lecture locale, comme sur iOS.
- Seules les séries de la source Suwayomi sont concernées, avec le compte réglé dans l'extension.

## Choix proposés (à corriger)
- Mihon entre dans `apps/mobile-android` par `git subtree`, pour pouvoir reprendre ses mises à jour.
- Identifiant d'app distinct (`app.bamboodoku`) et nom « Bamboodoku » : il s'installe à côté d'un Mihon officiel.
- La recherche de mises à jour de Mihon est coupée, sinon elle proposerait la version officielle.
- APK construit sur le Mac, sans Play Store ni publication GitHub.

## Terminé quand
- L'app se compile et les tests de Mihon et les nôtres passent.
- Sur un émulateur Android branché à un Suwayomi d'essai local (ta lecture réelle n'est pas touchée) : lu, non lu et page en cours passent dans les deux sens, et un changement fait hors connexion arrive ensuite.

## Laissé à la réalisation
Forme des requêtes, endroit des appels dans Mihon, file d'attente hors connexion, version du JDK.
