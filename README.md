# Patreon Downloader

Interface graphique simple (Windows, en français) pour télécharger le contenu des créateurs Patreon **auxquels tu es abonné** : images, vidéos, audio, archives, documents.
Le moteur de téléchargement est [gallery-dl](https://github.com/mikf/gallery-dl), intégré au programme.

> Le programme ne récupère que ce que ton compte a le droit de voir. Usage personnel uniquement : ne redistribue pas les fichiers téléchargés.

![Fenêtre principale de Patreon Downloader](docs/capture-principale.png)

## Téléchargement

**[⬇ Télécharger la dernière version (Patreon-Downloader.exe)](https://github.com/ulrikadam/patreon-downloader/releases/latest)**

Télécharge `Patreon-Downloader.exe` et double-clique dessus : rien à installer, pas besoin de Python.

Windows SmartScreen peut afficher un avertissement, car le programme n'est pas signé : clique sur « Informations complémentaires » puis « Exécuter quand même ».

## Démarrage rapide

1. **Créateurs** : colle l'adresse de la page du créateur (ou juste son nom), une par ligne.
2. **Connexion** : clique sur « Se connecter… », connecte-toi à Patreon dans la fenêtre qui s'ouvre. Le voyant passe à « Connecté ».
3. **Destination** : choisis le dossier où enregistrer les fichiers.
4. **Que télécharger ?** : coche les types de fichiers voulus.
5. Clique sur **Télécharger**.

## Fonctionnalités

- Plusieurs créateurs à la fois (adresse complète ou simple nom).
- Connexion à Patreon au choix :
  - **Intégrée** (recommandée) : une fenêtre Edge/Chrome séparée s'ouvre, tu te connectes, la session est récupérée automatiquement.
  - **Mon navigateur** : lecture directe des cookies de Firefox, Edge, Chrome, Brave, Opera, Vivaldi… (Firefox conseillé ; Chrome récent chiffre ses cookies).
  - **cookies.txt** : fichier exporté avec l'extension « Get cookies.txt LOCALLY ».
- Filtre par type de fichier (images, vidéos, audio, archives, documents, autres).
- Reprise : ce qui est déjà téléchargé n'est pas retéléchargé.
- Sauvegarde des infos de chaque post (titre, texte, date) en JSON.
- Pause aléatoire entre les requêtes pour ne pas être bloqué.
- Compteurs en direct (téléchargés, déjà présents, refusés, erreurs) et journal.

![Connexion via le navigateur installé](docs/capture-navigateur.png)

## Pour les développeurs

Ces étapes ne servent que si tu veux lancer ou modifier le code source. Pour simplement utiliser le programme, prends le `.exe` dans la section [Téléchargement](#téléchargement).

Lancer depuis le code (Python 3 requis) :

```powershell
py -m pip install -U gallery-dl
py patreon_downloader.py
```

ou double-clique sur `Lancer Patreon Downloader.bat`.

Recompiler le `.exe` soi-même : double-clique sur `build_exe.bat` (installe PyInstaller et crée `Patreon Downloader.exe`).

## Confidentialité

La session Patreon (cookies) est enregistrée uniquement sur ton ordinateur, dans `%USERPROFILE%\.patreon_downloader\`. Elle donne accès à ton compte : ne la partage jamais. Le bouton « Oublier la session » la supprime.
