# Réglages de téléchargement par série : conception

## Intention
Choisir, depuis la page de suivi, ce que le serveur télécharge pour chaque série, et libérer de la place en retirant des chapitres.

## Objectifs
- Activer ou désactiver le téléchargement d'une série.
- Prendre tous les chapitres ou une plage de numéros.
- Activer ou désactiver à part les nouveaux chapitres.
- Voir les chapitres d'une série et supprimer ceux qui sont hors plage.

## Non inclus
- Une modification de Suwayomi ou des applications iOS et Android.
- Des réglages différents par compte.
- La suppression automatique, et l'effacement des copies sur les téléphones.
- L'ajout ou le retrait d'une série d'une bibliothèque.

## À éviter
- Qu'un chapitre supprimé revienne tout seul.
- Que la mise à jour lance d'un coup des téléchargements ou change ce qui est pris aujourd'hui.
- Qu'un réglage efface des fichiers.

## Contraintes
- Suwayomi n'active les nouveaux chapitres que par compte : ce réglage par série revient à notre service.
- Les fichiers sont partagés entre comptes : supprimer un chapitre le retire à tous les lecteurs.
- La page garde son identifiant actuel (compte principal).

## Approches
- **A. Le service gère tout (choisie).** Téléchargement automatique de Suwayomi coupé ; réglages respectés à coup sûr ; les nouveautés attendent si le service est arrêté.
- **B. Suwayomi continue, le service retire ensuite.** Moins à changer ; un chapitre non voulu peut partir et la source est sollicitée pour rien.

## Comportement
- **Par défaut** (séries actuelles et futures) : activé, tous les chapitres, nouveaux activés. C'est le comportement d'aujourd'hui.
- **Plage** : par numéro de chapitre, « du » et « au » compris, « au » facultatif. Un chapitre sans numéro n'est pris qu'avec « tous ».
- **Nouveau chapitre** : numéro au-dessus du plus haut connu au dernier enregistrement des réglages de la série (ou à son arrivée). La plage porte sur les chapitres existants à ce moment-là.
- **Nouveaux activés** : les nouveaux sont mis en file dès que le service les voit, sans le rythme lent ni le quota du jour, mais en respectant la pause après un échec. Ils sont découverts par la mise à jour de bibliothèque de Suwayomi.
- **Désactiver ou réduire** : rien n'est effacé ; le chapitre en attente qui n'est plus voulu est retiré de la file.
- **Verrou** : avec le téléchargement activé, un chapitre de la plage ne se supprime pas. Le serveur refuse, pas seulement la page.
- **Supprimer** : après confirmation, le fichier quitte le disque pour tous les comptes, et le chapitre n'est plus jamais pris, sauf si un enregistrement ultérieur des réglages le met dans la plage.
- Une série verrouillée entière se libère en désactivant son téléchargement.

## La page
Chaque carte de série se déplie :

```
Devil Butler · 120 / 300 chapitres
[x] Télécharger    ( ) tous   (•) du [50] au [120]
[x] Nouveaux chapitres                          [Enregistrer]
▸ Chapitres                  [Supprimer la sélection]
   [ ] 12   téléchargé
       50   téléchargé   dans la plage
       51   en attente   dans la plage
```

## Choix proposés (à corriger)
- Sélection multiple pour supprimer plusieurs chapitres d'un coup.
- Les réglages sont rangés par le service, à côté de ceux du rythme.
- Un téléchargement demandé à la main depuis un téléphone ou l'interface de Suwayomi reste possible, même hors plage.

## Terminé quand
- Sur un Suwayomi d'essai : la plage, les deux interrupteurs et la suppression se comportent comme ci-dessus, et le fichier supprimé quitte le disque sans revenir.
- Sur ton serveur : la page est déployée et aucune série ne change de comportement avant que tu touches un réglage.

## Laissé à la réalisation
Forme des routes, stockage, découpage de la page.
