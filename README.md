# Vue caméra 360

Transforme un panorama **Apple Plans Look Around** ou **Google Street View** en photo « appareil photo » : perspective rectiligne, focale en mm, verticales droites (décentrement), aux formats et résolutions de Nano Banana (1K / 2K / 4K).

## Fonctionnement

1. On colle un lien Apple Plans (Look Around), un lien Google Maps ou Google Earth ouvert en Street View, ou des coordonnées `lat, lon` (le menu Apple / Google choisit alors la source).
2. `serveur.py` récupère la prise de vue du lien (ou la plus proche) avec [streetlevel](https://github.com/sk-zk/streetlevel), l'assemble en image 360° équirectangulaire et la met en cache dans `panos/`.
3. `vue_camera.html` reprojette la sphère en perspective (WebGL), dans la même direction que la vue du lien.
4. On cadre, puis on exporte en JPEG ou PNG.

### Réglages

- **Focale** équivalente 24×36 : angle horizontal = 2·arctan(36 / 2f), calculé sur le grand côté du cadre.
- **Verticales droites** : l'appareil reste horizontal et on décentre l'objectif (comme un objectif à décentrement).
- **Roulis** pour redresser l'horizon.
- **Modèle** : Nano Banana, GPT Image, Muse, Seedream ou H3 Image. Les formats et résolutions proposés sont ceux du modèle, avec ses dimensions natives exactes (le cadre suit le ratio optimal du modèle).
- **Autres dates** : liste des prises de vue proches, en gardant la direction visée. Pour Google, seule la date de la prise de vue chargée est connue d'avance (« date ? » pour les voisines).
- L'interface indique la définition réellement disponible dans la source pour le cadrage choisi.

## Installation (Windows)

1. Installez [Python 3.10+](https://www.python.org/downloads/) en cochant **Add python.exe to PATH**.
2. Double-cliquez sur `Installer.bat`, qui installe les dépendances. Si PyTorch est déjà installé (y compris en version GPU), il est conservé. Sinon, la version CPU est installée (environ 1 Go).

Ou à la main :

```bash
pip install -r requirements.txt
pip install --no-deps streetlevel pyequilib
pip install torch torchvision --index-url https://download.pytorch.org/whl/cpu
```

## Utilisation comme application

`Installer.bat` crée un raccourci **Vue caméra 360** dans le menu Démarrer et sur le Bureau (ou `python creer_raccourcis.py` ; `--retirer` pour les enlever). Il ouvre l'outil dans sa propre fenêtre Chrome (ou Edge), sans barre d'adresse ni console. Le serveur tourne en arrière-plan et s'arrête tout seul environ 3 minutes après la fermeture de la fenêtre. Ses messages vont dans `serveur.log`.

L'outil est aussi une application web installable (menu du navigateur > Installer). Une fenêtre installée ainsi ne démarre pas le serveur : passez plutôt par le raccourci.

## Utilisation

Double-cliquez sur `Lancer vue camera.bat` (ou lancez `python serveur.py`), puis ouvrez http://localhost:8360. Laissez la fenêtre du serveur ouverte pendant l'utilisation.

On peut aussi ouvrir `vue_camera.html` seul et y glisser une image 360° équirectangulaire. Il n'y a alors pas de chargement par lien.

`get_lookaround.py` est un script autonome qui télécharge un seul panorama.

## Avertissement

Cet outil utilise l'accès non officiel à Look Around et Street View fourni par `streetlevel`. Les images restent la propriété d'Apple et de Google. Réservez-le à un usage personnel ou de travail (repérage, références), dans le respect de leurs conditions d'utilisation.
