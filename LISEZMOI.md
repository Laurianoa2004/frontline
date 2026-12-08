# FRONT LINE v5 — FPS multijoueur en ligne (PC et téléphone)

**Jouer en ligne : https://frontline-f87l.onrender.com**

Match à mort en 3D dans le navigateur, avec 4 univers, 30 niveaux, des défis, 10 armes à débloquer et des bots.

## 1. Jouer sur ton PC

1. Installe Python 3.9+ : https://www.python.org/downloads/ (coche **« Add Python to PATH »**).
2. Double-clique sur **`lancer.bat`**. Le navigateur s'ouvre sur `http://localhost:8080`.
3. Amis sur le même Wi-Fi : envoie-leur l'adresse `http://192.168.x.x:8080` affichée dans la fenêtre noire.

Ta progression (niveau, défis, armes) est enregistrée dans `frontline.db`, à côté du serveur.
Chaque navigateur a son propre profil, mémorisé automatiquement.

## 2. Mettre le jeu en ligne (amis chez eux, n'importe où)

Le jeu a besoin d'un **serveur qui reste allumé et qui accepte les WebSockets**.
Vercel et Netlify ne conviennent pas : ils ne gardent pas de connexion ouverte.
La solution la plus simple, et gratuite, est **Render**.

### Étape A — Mettre le code sur GitHub
Crée un dépôt (par exemple `frontline`) sur ton compte GitHub et envoie-y tout le dossier
(`server.py`, `static/`, `requirements.txt`, `render.yaml`…).

### Étape B — Créer une base de données gratuite pour les profils (recommandé)
Sur Render gratuit, les fichiers sont effacés à chaque redémarrage, donc `frontline.db` serait perdu.
1. Crée un projet gratuit sur https://supabase.com.
2. Va dans **Connect** et copie la chaîne de connexion **Session pooler**
   (elle commence par `postgresql://postgres.xxxx:MOT_DE_PASSE@...`).

### Étape C — Déployer sur Render
1. Crée un compte sur https://render.com et connecte ton GitHub.
2. Clique sur **New → Blueprint** et choisis ton dépôt : Render lit `render.yaml` tout seul.
3. Quand il demande `DATABASE_URL`, colle la chaîne de Supabase.
4. Au bout de 2 à 3 minutes, tu obtiens une adresse du type **`https://frontline-xxxx.onrender.com`**.

**C'est ce lien que tu envoies à tes amis** : ils l'ouvrent dans Chrome, Edge ou Firefox, chez eux, et vous jouez ensemble.

### À savoir sur l'offre gratuite de Render
- Le serveur **s'endort après 15 minutes sans joueur**. La première personne qui ouvre le lien
  attend environ 30 secondes à 1 minute ; le menu indique « nouvel essai… » puis se connecte tout seul.
- Pendant une partie, le serveur reste éveillé.
- Pour un serveur toujours allumé : offre Starter de Render (payante), Railway ou un petit VPS.
- Choisis une région proche (Frankfurt) pour une meilleure latence en France.

## 3. Salles privées : jouer entre amis

Dans le menu **Jouer → Salle** :
- **Publique** : tu rejoins la partie ouverte à tous.
- **Créer ma salle** : choisis le mode (par défaut *Équipe contre l'IA*), le nombre de robots et la difficulté,
  puis clique sur **Créer ma salle**. Tu reçois un **code à 5 lettres** (ex. `JTYZ5`).
- **Code ami** : entre le code reçu pour rejoindre la salle d'un ami.

Pour inviter : **Échap** (ou **II** sur téléphone) → **Copier le lien** ou **Partager**.
Le lien ressemble à `https://frontline-f87l.onrender.com/?salle=JTYZ5` : en l'ouvrant, ton ami arrive
directement sur la bonne salle. Seul l'**hôte** (le créateur) peut changer le mode. S'il part, un autre joueur
devient l'hôte. La salle se ferme quand tout le monde est parti. 10 joueurs maximum par salle.

## 4. Nouveautés de combat

### Ambiance cinéma (v10)
- **Ville en ruine** : crépuscule bleu-vert, gratte-ciel géants en ruine avec fenêtres allumées et antennes, incendies avec flammes, lueurs et braises, cendres qui tombent, oiseaux qui tournent dans le ciel.
- **Station arctique** : crépuscule rose et gris, neige beaucoup plus dense, forêt de sapins enneigés et arbres nus autour de la base, neige sur les toits et les caisses, feux de camp avec banc, poteaux électriques avec câbles.
- **Étalonnage des couleurs** propre à chaque univers en qualité haute, fumée d'explosion plus réaliste.
- **Soldats** : fusil tenu devant la poitrine et sac à dos ; brassard et bande de casque à la couleur de l'équipe.

### Graphismes réalistes et coffres d'armes (v9)
- **Qualité moyenne et haute** : ciel photo (HDR) qui éclaire la scène, rendu « cinéma » (tone mapping ACES), brouillard réaliste, textures photo et de relief (terre craquelée, briques, enduit, pierres, bois, métal rouillé, asphalte, neige, sous-bois), sacs de sable empilés un par un, conteneurs à nervures, caisses arrondies, corniches, fenêtres (certaines éclairées en ville), flaques, cailloux, herbe sèche, colonne de fumée au loin, lampadaires allumés.
- **Soldats animés** (repos, marche, course) en qualité moyenne et haute, avec un **brassard à la couleur de l'équipe** (et une bande sur le casque en mode équipes). En qualité basse : soldats en cubes avec sac à dos et brassard.
- **Qualité haute** : halo lumineux (bloom), vignettage et léger grain.
- **Qualité basse** : aussi légère qu'avant (dégradé de ciel, textures générées, pas de fichier lourd à télécharger).
- **Effets** : douilles éjectées, impacts selon la matière (étincelles sur le métal, éclats de bois, poussière de pierre ou de terre, neige), trous de balle qui disparaissent, flamme du canon en étoile, explosions avec débris et fumée qui monte.
- **Coffres d'armes** (4 à 5 par carte, halo doré) : approche-toi et appuie sur **E** (bouton OUVRIR sur téléphone). 4 à 6 armes sortent et s'étalent devant le coffre, avec leur nom et leur rareté : commune (blanc), rare (bleu), épique (violet), légendaire (or : Barrett, Minigun, RPG-7). Regarde une arme et appuie sur **E** pour l'échanger : ton ancienne arme reste au sol. Les armes non prises disparaissent après 30 s, le coffre se recharge en 60 à 90 s. Chaque coffre contient toujours une arme longue portée, une arme d'assaut et une arme de combat rapproché. L'arme d'un coffre est à toi jusqu'à ta prochaine mort, même si tu n'as pas encore le niveau.
- **Armes rangées par style** dans l'Arsenal : Tireur d'élite / campeur, Assaut / rusher, Corps à corps, Lourd. Visée plus lente pour les snipers, plus rapide et plus précise en courant pour l'assaut et le corps à corps. Un tir à la tête au L115 ou au Barrett tue toujours.
- **Nouvelles armes** : Remington 870 (fusil à pompe, niveau 3) et M14 EBR (DMR à lunette ×2 à ×4, niveau 9).
- **Tours de tir** sur chaque carte (plate-forme à 4 m avec escalier et sacs de sable) pour les snipers.

### Arsenal étendu (v8)
- **Nouvelles armes** : Uzi (niv. 2), Dragunov SVD à lunette (niv. 4), Glock 18 automatique (niv. 6), Vector (niv. 8), P90 (niv. 11), Magnum .44 (niv. 14), SCAR-H (niv. 15), **RPG-7** lance-roquettes (niv. 16), **AA-12** fusil à pompe automatique (niv. 20), **Minigun** (niv. 24, les canons doivent tourner avant de tirer, tu marches moins vite).
- **Grenades** : touche **G** = grenade létale (Grenade, Semtex collante niv. 3, Cocktail Molotov niv. 9) ; touche **F** = grenade tactique (Fumigène qui aveugle aussi les robots, Grenade flash niv. 6). Sur téléphone : boutons GREN. et TACT.
- **Atouts** (un au choix) : Gilet pare-balles (200 PV), Sprinteur (niv. 4), Main sûre (niv. 7), Artificier (niv. 12, une grenade de plus de chaque).
- **Série de 7** : pluie de missiles (touche **7** ou bouton MISSILES), qui vise automatiquement les ennemis.
- Tout se choisit dans l'onglet **Arsenal** ou dans le menu pause.

### Viser comme un sniper
1. Équipe le L115, le Dragunov SVD ou le Barrett .50.
2. **Clic droit** (maintenu) pour regarder dans la lunette. Sur téléphone : bouton VISER.
3. **Molette** ou touches **+ / −** pour zoomer (jusqu'à ×12, ×16 avec le Barrett). Sur téléphone : ZOOM + / ZOOM −.
4. Maintiens **Maj** pour retenir ta respiration et stabiliser la visée (bouton SOUFFLE sur téléphone).
5. Le télémètre indique la distance de la cible ; tire au clic gauche.

- **Plus résistant** : 150 points de vie, régénération après 3 s, protection de 2,5 s à la réapparition.
  Les robots visent moins bien et font moins de dégâts.
- **Séries d'éliminations** (sans mourir) :
  - 3 éliminations → **Drone espion** (touche **4**) : tous les ennemis apparaissent sur le radar pendant 20 s,
    pour toute ton équipe.
  - 5 éliminations → **Frappe aérienne** (touche **5**) : vise un endroit, 3 explosions tombent 2,5 s plus tard.
    Les coéquipiers ne sont pas touchés.
- **Ravitaillements** : chaque soldat éliminé laisse une caisse verte (25 s). Passe dessus : +50 PV,
  munitions et grenades rechargées.
- **Snipe amélioré** : le L115 est disponible dès le niveau 1. Dans la lunette, **molette** (ou **+ / −**) pour zoomer
  (L115 : ×4, ×6, ×8, ×12 · Barrett : ×4 à ×16), télémètre (distance en mètres, en rouge sur un ennemi),
  **Maj** pour retenir sa respiration et stabiliser la visée (4 s, puis récupération), vue qui porte plus loin.
  Sur téléphone : boutons **ZOOM + / ZOOM −** et **SOUFFLE**.
- **Mouvements tactiques** : **C** s'accroupir (appui = bascule, **Ctrl** maintenu = temporaire), **X** s'allonger
  (très précis, visée de sniper presque immobile, difficile à toucher), **C** ou **Ctrl** pendant un sprint = **glissade**,
  **A / E** (Q / E en QWERTY) **se pencher** pour tirer depuis un coin de mur, **Espace** devant un muret ou une caisse
  = **escalade**. Sur téléphone : boutons **ACCR.**, **ALLONGÉ** et **◀ ▶** pour se pencher.
- **Chat** : **T** ou **Entrée** pour écrire, **Entrée** pour envoyer (bouton 💬 sur téléphone).
- **Classement mondial** : onglet **Profil**, les 10 meilleurs joueurs.
- Nouveaux défis : *Soutien aérien* et *Récupérateur*.

## 5. Modes de jeu

| Mode | Principe |
|---|---|
| **Chacun pour soi** | Tout le monde contre tout le monde. Premier à 30 éliminations. Des bots complètent la partie. |
| **Équipe contre l'IA** | Tous les joueurs ensemble (équipe bleue) contre des robots (équipe rouge). Tu choisis le **nombre d'ennemis** (2 à 12) et la **difficulté** : Facile, Normal, Difficile, Vétéran. |
| **Équipe contre équipe** | Les joueurs sont répartis en deux équipes (bleue, rouge), complétées par des bots si vous êtes peu nombreux. |

En équipe : première équipe à **50 éliminations** (ou meilleur score après 10 min), **pas de tir ami**,
les noms des coéquipiers restent visibles à travers les murs et ils apparaissent en bleu sur le radar.

**Choisir le mode** :
- dans le menu, onglet **Jouer → Mode de jeu**, avant de rejoindre ;
- en pleine partie : **Échap** (ou **II** sur téléphone) → **Mode de jeu** → **Lancer ce mode**.
  La manche redémarre sur le même univers pour tout le serveur.

Nouveaux défis : **Frères d'armes** (gagner des manches en équipe) et **Chasseur de robots** (éliminer des bots).
Bonus d'XP en équipe : victoire d'équipe +500, meilleur joueur de l'équipe +200.

## 6. Jouer sur téléphone

Ouvre le lien du jeu dans Chrome (Android) ou Safari (iPhone), puis **tourne le téléphone en mode paysage**.
Les commandes tactiles s'affichent automatiquement :
- **Pouce gauche** : le joystick apparaît là où tu poses le doigt. Pousse-le à fond vers l'avant pour sprinter.
- **Pouce droit** : glisse sur la moitié droite de l'écran pour viser. Tu peux aussi glisser en gardant le doigt sur **FEU**.
- **Boutons** : FEU, VISER (appui = active/désactive), SAUT, ACCR., RECH., GREN., COUT., ARME (change d'arme).
- **☰** affiche le classement, **II** met en pause et permet de changer d'équipement.

Téléphones et ordinateurs jouent ensemble sur le même serveur.

## 7. Fluidité et réglages graphiques

Dans le menu **Jouer → Graphismes** :
- **Auto** (par défaut) : le jeu détecte l'appareil. Les téléphones et petits PC passent en **Bas**.
- **Bas** : sans ombres, éclairage simplifié, moins de décor et de particules, brouillard plus proche.
- **Moyen** : ombres légères.
- **Élevé** : ombres douces, anticrénelage, tout le décor.

La **résolution s'adapte toute seule** : si les images par seconde passent sous 45, le jeu baisse un peu la
résolution, puis la remonte quand ça va mieux. Coche **« Afficher les FPS »** pour voir les images par seconde.

Optimisations internes : toute la carte est fusionnée en une quinzaine de blocs au lieu de 250 à 370 objets,
les soldats en 3 pièces au lieu de 14, les particules et traçantes en un seul objet chacun,
les collisions ne testent que les obstacles proches, et l'interface ne se redessine que quand elle change.

## 8. Progression

- **XP** : élimination +100, tir à la tête +50, couteau +50, grenade +25, longue distance (40 m+) +50,
  séries de 3/5/10/15 éliminations (+150/+300/+600/+1000), fin de manche +100, victoire +500.
- **30 niveaux et 13 grades**, de Recrue à Général.
- **Armes débloquées par niveau** :

| Niveau | Arme |
|---|---|
| 1 | M4A1, MP5, L115 (sniper), M9, couteau |
| 5 | AK-47 |
| 7 | SPAS-12 (fusil à pompe) |
| 10 | Desert Eagle |
| 13 | M249 (mitrailleuse) |
| 18 | Barrett .50 |

- **Camouflages de maîtrise** par arme : Forêt (25 éliminations), Urbain (75), Or (150).
- **13 défis à 3 paliers** (I, II, III) : Tueur, Tireur d'élite, Inarrêtable, Longue portée, Artificier,
  Lame silencieuse, Champion, Globe-trotter… Chaque palier rapporte 250, 750 puis 2 000 XP.

## 9. Univers (rotation à chaque manche)
1. **Base du désert** : bâtiments en ruine, tour de sniper, conteneurs.
2. **Ville en ruine** : rues, immeubles à deux sorties, voitures, au crépuscule.
3. **Station arctique** : neige qui tombe, station centrale, cuves, blocs de glace.
4. **Temple de la jungle** : temple à étages (saute de palier en palier), ruines, forêt dense.

## 10. Commandes (clavier/souris)

| Touche | Action |
|---|---|
| ZQSD / WASD | Se déplacer |
| Clic gauche / droit | Tirer / viser |
| Maj · Espace | Sprinter · sauter (ou escalader un muret) |
| C · X | S'accroupir · s'allonger (C en sprintant = glissade) |
| A / E (Q / E en QWERTY) | Se pencher à gauche / à droite |
| R · G · V | Recharger · grenade · coup de couteau |
| 4 · 5 | Drone espion · frappe aérienne (si disponibles) |
| T ou Entrée | Écrire dans le chat |
| 1 / 2 / 3, molette | Arme principale / secondaire / couteau |
| Tab | Classement |
| Échap | Pause, changement d'équipement, sensibilité |

## 11. Réglages du serveur (variables d'environnement)

| Variable | Effet | Défaut |
|---|---|---|
| `BOTS` | nombre de combattants visé, complété par des bots (`0` = aucun) | 5 |
| `BOT_SKILL` | précision des bots : 0.5 facile, 1 normal, 1.5 difficile | 1.0 |
| `KILL_LIMIT` | éliminations pour gagner (chacun pour soi) | 30 |
| `TEAM_KILL_LIMIT` | éliminations d'équipe pour gagner | 50 |
| `MODE` | mode au démarrage : `ffa`, `coop`, `tdm` | ffa |
| `MATCH_TIME` | durée d'une manche (secondes) | 600 |
| `DATABASE_URL` | base PostgreSQL pour les profils (Supabase…) | SQLite local |
| `MAX_HP` | points de vie des soldats | 150 |
| `BOT_DMG` | multiplicateur des dégâts des robots | 0.6 |
| `UNLOCK_ALL` | `1` = toutes les armes débloquées (tests) | — |

Sous Windows, pour tester avec toutes les armes :
```
set UNLOCK_ALL=1
python server.py
```
