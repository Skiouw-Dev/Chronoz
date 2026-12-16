# Chronoz

Chronomètre de donjons pour **Wakfu**. Chronoz lit uniquement le fichier `wakfu.log` du jeu : il ne touche ni au client ni à sa mémoire.

- Chrono du temps passé **en combat**, salle par salle, avec l'écart sur ton record
- Reconnaissance automatique du donjon (appris dès le premier passage)
- Historique par palier puis par type de donjon
- Mini interface « Splits » à poser sur l'écran de Wakfu
- 6 thèmes : Grimoire, HUD Néon, Bonta, Brâkmar, Sufokia, Stasis
- Mises à jour automatiques depuis les Releases GitHub

## Installation
Télécharge `Chronoz-Setup.exe` dans la dernière [Release](../../releases/latest) et lance-le.

## Publier une nouvelle version
1. Modifie le code, puis change le numéro dans `version.txt` (ex. `1.2.0`).
2. Pousse sur `main` : GitHub construit `Chronoz-Setup.exe` et publie la Release `v1.2.0` tout seul.
3. Chronoz propose la mise à jour au prochain lancement.
