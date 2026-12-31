# App Android

Fork de Mihon dans `apps/mobile-android`, avec la synchro de lecture Suwayomi (lu, non lu, page en cours).

## Construire

```sh
export JAVA_HOME="/Applications/Android Studio.app/Contents/jbr/Contents/Home"
export ANDROID_HOME="$HOME/Library/Android/sdk"
cd apps/mobile-android
./gradlew :app:testDebugUnitTest
./gradlew :app:assembleRelease
```

L'APK est dans `app/build/outputs/apk/release/` (`app-arm64-v8a-release.apk` pour un téléphone récent).

## Clé de signature

`~/.android/bamboodoku.jks`, mot de passe dans `apps/mobile-android/keystore.properties` (ignoré par Git).
**Sauvegarder les deux** : sans eux, une nouvelle version ne s'installe pas par-dessus l'ancienne.

## Installer et régler

1. Installer l'APK sur le téléphone.
2. Ajouter le dépôt d'extensions `https://github.com/suwayomi/tachiyomi-extension/raw/repo/index.pb`,
   installer « Suwayomi » et l'approuver.
3. Dans les réglages de l'extension : adresse du serveur, « Login Mode » sur « UI Login », identifiant et mot de passe.
4. Ajouter les séries de la source Suwayomi à la bibliothèque.

Ne pas activer de suivi Suwayomi : il n'existe plus, la synchro le remplace et fonctionne seule.

## Quand la synchro a lieu

À l'ouverture et à la sortie de l'app, à l'ouverture d'une série, en quittant le lecteur, en marquant un chapitre
et après une mise à jour de la bibliothèque. Serveur injoignable : rien n'est affiché, la synchro suivante reprend.

## Reprendre les mises à jour de Mihon

```sh
git subtree pull --prefix=apps/mobile-android https://github.com/mihonapp/mihon <tag> --squash
```

Notre code est dans `app/src/main/java/mihon/bamboodoku/`. Les fichiers de Mihon touchés ne reçoivent que des appels.
