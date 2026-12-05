# Patreon Downloader

Interface graphique simple (Windows, en français) pour télécharger le contenu des créateurs Patreon **auxquels tu es abonné** : images, vidéos, audio, archives, documents.
Le moteur de téléchargement est [gallery-dl](https://github.com/mikf/gallery-dl), intégré au programme.

> Le programme ne récupère que ce que ton compte a le droit de voir. Usage personnel uniquement : ne redistribue pas les fichiers téléchargés.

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

## Utilisation

### Avec Python

```powershell
py -m pip install -U gallery-dl
py patreon_downloader.py
```

Ou double-clique sur `Lancer Patreon Downloader.bat` (installe gallery-dl si besoin).

### Version .exe autonome

Double-clique sur `build_exe.bat` : il crée `Patreon Downloader.exe`, qui fonctionne sans Python installé.

## Confidentialité

La session Patreon (cookies) est enregistrée uniquement sur ton ordinateur, dans `%USERPROFILE%\.patreon_downloader\`. Elle donne accès à ton compte : ne la partage jamais. Le bouton « Oublier la session » la supprime.
