# FRONT LINE

**Jouer : https://frontline-f87l.onrender.com** (le premier chargement peut prendre jusqu'à une minute si le serveur dormait)

FPS multijoueur en ligne dans le navigateur (PC et téléphone), style Call of Duty.

- 4 univers en rotation : désert, ville en ruine, station arctique, jungle
- 3 modes : chacun pour soi, équipe contre l'IA, équipe contre équipe
- 30 niveaux, 13 grades, 15 défis, 10 armes à débloquer, camouflages de maîtrise
- Bots [IA] réglables (nombre, difficulté)
- Commandes tactiles et graphismes adaptatifs pour les appareils modestes

Serveur : Python (aiohttp + WebSocket), profils en SQLite ou PostgreSQL.
Client : un seul fichier HTML avec Three.js.

Voir `LISEZMOI.md` pour lancer le jeu et le mettre en ligne.
