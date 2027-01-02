# Fab-Dash — Guide complet

[English](GUIDE.md) · **Français** · [Español](GUIDE.es.md) · [Retour au README](../README.fr.md)

Ce guide décrit toutes les fonctions de Fab-Dash, sa configuration et son fonctionnement interne. Pour l'installation rapide, voir le [README](../README.fr.md#démarrer).

Les captures montrent une machine d'exemple (deux GPU, llama-swap et quelques services Docker Compose) avec des mesures simulées.

## Sommaire

1. [Vue d'ensemble](#1-vue-densemble)
2. [Tableau de bord](#2-tableau-de-bord)
3. [Services à variantes et à moteurs](#3-services-à-variantes-et-à-moteurs)
4. [Journaux](#4-journaux)
5. [Onglets intégrés](#5-onglets-intégrés)
6. [Mises à jour (onglet Updates)](#6-mises-à-jour-onglet-updates)
6 bis. [Espace disque (onglet Disques)](#6-bis-espace-disque-onglet-disques)
7. [Aide](#7-aide)
8. [Présentations](#8-présentations)
9. [Langues](#9-langues)
10. [Paramètres](#10-paramètres)
11. [Référence de configuration](#11-référence-de-configuration)
12. [Fonctionnement interne](#12-fonctionnement-interne)
13. [Sécurité](#13-sécurité)
14. [Installation, mise à jour, dépannage](#14-installation-mise-à-jour-dépannage)

---

## 1. Vue d'ensemble

Fab-Dash est une page web unique pour une machine d'IA locale. Elle montre en temps réel les GPU NVIDIA, le CPU, la RAM et les disques, pilote les modèles de [llama-swap](https://github.com/mostlygeek/llama-swap) et les services Docker Compose, et intègre vos autres applications web en onglets.

- **Composants** : `fabdash.py` (serveur, bibliothèque standard Python seulement) et `index.html` (interface HTML, CSS et JavaScript, sans dépendance ni CDN).
- **Prérequis** : Linux, Python 3.9 ou plus récent ; `nvidia-smi` pour les GPU ; Docker avec le plugin Compose pour les services ; llama-swap facultatif.
- **Port par défaut** : `8095`, sur `127.0.0.1`.

![Tableau de bord](img/guide/fr-overview.webp)

La page comporte cinq onglets fixes, puis un onglet par application intégrée, puis le bouton Paramètres :

| Onglet | Contenu |
|---|---|
| **Tableau de bord** | état des GPU, services, cartes GPU et machine, modèles llama-swap, blocs des services à variantes |
| **Journaux** | journal des actions de Fab-Dash, journal de llama-swap, journaux de chaque service |
| **Updates** | mises à jour des images Docker et des sources, commandes à copier |
| **Disques** | espace disque : volumes, plus gros dossiers, fichiers de modèles (orphelins, doublons), Docker |
| **Aide** | votre propre aide (Markdown), ou l'aide livrée avec Fab-Dash |
| **Applications intégrées** | interface web d'une autre application, en pleine hauteur |
| **Paramètres** | toute la configuration, en formulaires ou en JSON |

L'en-tête affiche le logo, le nom (`title`, nom de la machine par défaut) et le sous-titre (`subtitle`), les onglets, le bouton Paramètres, la liste des présentations et la date. L'onglet ouvert est mémorisé par le navigateur. La page tient sur un écran de 1920 × 1000 sans défilement.

## 2. Tableau de bord

### 2.1 État GPU

Une pastille « *N* GPU · *VRAM utilisée* / *VRAM totale* Go », le bouton **Libérer les GPU** (décharge le modèle de llama-swap et arrête tous les services GPU) et une phrase de synthèse : « GPU libres », « GPU occupés par *modèle + service* », ou l'action en cours.

Un bandeau rouge apparaît en dessous pour une **erreur d'action** (effaçable par « × », sinon elle disparaît au bout de 10 minutes) ou pour l'alerte **« GPU vides »** : un modèle est chargé mais les GPU utilisent moins de 1 Go au total depuis 20 s, signe d'un modèle qui tourne sur le CPU (conteneur qui a perdu l'accès aux GPU). Les modèles d'embeddings, de voix et de reranking sont ignorés.

### 2.2 Services

Une case par service, dans l'ordre de la configuration, plus une case **llama-swap** en tête si llama-swap est configuré.

| État | Signification |
|---|---|
| arrêté | aucun conteneur du projet compose en marche |
| démarrage… | conteneur lancé, URL de santé pas encore au vert |
| prêt | conteneur lancé et URL de santé OK |
| dossier introuvable | le dossier `dir` n'existe pas |
| erreur docker | `docker compose` a échoué |

Boutons : **Démarrer**, **Arrêter**, **↗** (ouvre l'application sur le port du service, avec l'hôte utilisé dans le navigateur), et **Bench** pour un service qui déclare un modèle de bench. Le badge « gpu » marque un service soumis au mode exclusif.

**Case llama-swap** : **Démarrer** recharge le dernier modèle principal utilisé (gardé dans `data/last_model.json`, mis à jour aussi quand un autre client charge un modèle), **Arrêter** décharge le modèle sans arrêter le conteneur. Si le conteneur est arrêté (« injoignable »), **Démarrer** le relance (`docker compose up -d` dans `llama_swap.dir`) sans charger de modèle.

### 2.3 Cartes GPU et carte machine

Chaque **carte GPU** montre une jauge de charge, la VRAM, la température, la puissance, deux courbes sur 2 minutes (charge, et VRAM en échelle automatique) et les processus qui utilisent la carte, avec le nom de leur conteneur Docker.

La **carte machine** montre la jauge et la température du CPU, la charge moyenne, une barre par thread, la RAM et le swap, l'occupation des disques configurés, une courbe de RAM, les débits de lecture et d'écriture de chaque disque local et les échanges de swap (des échanges réguliers signalent un manque de RAM).

Les mesures ne sont prises que quand une page est ouverte : sans visiteur, Fab-Dash n'appelle pas `nvidia-smi`.

### 2.4 Modèles llama-swap

Une carte par modèle de chat déclaré dans llama-swap : nom, fichier, contexte, répartition entre cartes, badges **vision** et **draft** (lus dans le `config.yaml` de llama-swap), dernier débit mesuré, boutons **Charger** / **Décharger** et **Bench**. Les modèles annexes (embeddings, voix, transcription…) sont regroupés sur une ligne, avec une pastille verte quand ils sont chargés. Les modèles « peer » (autres serveurs relayés par llama-swap) n'ont pas de carte.

**Bench** : charge le modèle si besoin, puis envoie deux fois une demande longue (« Écris 1500 mots sur l'histoire de l'informatique. », 2 000 tokens, température 0) ; le premier essai sert d'échauffement, seul le second est retenu. Le débit vient de `timings.predicted_per_second` de llama.cpp. Résultats dans `data/bench.json`, historique complet dans `data/bench-history.jsonl` et tableau dans `data/bench-report.md`.

Le bouton **Ouvrir ↗** du bloc ouvre l'interface `/ui/` de llama-swap. Laissez l'URL de llama-swap vide dans les Paramètres pour masquer tout ce qui le concerne.

### 2.5 Mode exclusif

Les GPU ne peuvent pas porter à la fois un gros modèle et un service GPU. La case **Mode exclusif** (cochée par défaut) évite le conflit :

| Action | Mode exclusif | Sans mode exclusif |
|---|---|---|
| Charger un modèle | arrête d'abord les services GPU | charge sans rien arrêter |
| Démarrer un service GPU | décharge le modèle et arrête les autres services GPU | démarre sans rien arrêter |
| Démarrer un service sans GPU | démarre sans rien arrêter | idem |
| Libérer les GPU | décharge et arrête tout | idem |

Sans mode exclusif, c'est à vous de vérifier que la VRAM suffit.

### 2.6 Confirmation, une action à la fois, annulation

Toute action qui change l'état demande un second clic dans les 4 secondes. Une seule action tourne à la fois ; le bandeau sous l'état GPU la rappelle avec un bouton **Annuler**, qui interrompt les attentes, tue une commande `docker compose` en cours et décharge un modèle à moitié chargé.

## 3. Services à variantes et à moteurs

Une case de service peut porter un **menu**, de deux sortes.

**Variantes** : la case lance, au choix, l'un de plusieurs services compose d'un même projet, qui ne tournent jamais ensemble (par exemple deux modèles d'un même moteur d'inférence, sur les mêmes GPU).

- Le menu de la case choisit la variante ; **Démarrer** lance son service compose (avec ses profils compose s'il en a), **Arrêter** arrête celle qui tourne.
- Un **bloc à part**, à droite des modèles llama-swap, affiche une carte par variante : nom, note, **taille de contexte** (champ `ctx`, sinon variable `CONTEXT`, `CTX_SIZE` ou `CTX` du service dans le `docker-compose.yml`), dernier débit mesuré, **Démarrer** / **Arrêter**, **Bench** (si la variante déclare un modèle de bench, joint par llama-swap) et **Ouvrir ↗**.
- Chaque variante a son propre débit mesuré et sa source dans l'onglet Journaux.

![Bloc d'un service à variantes](img/guide/fr-variant-block.webp)

**Moteurs** : la case lance une application (par exemple une interface de Claude Code) branchée sur le moteur choisi. Chaque moteur a un fichier de profil `<profil>.env` dans le dossier du service et, soit un **service moteur** (un autre service de Fab-Dash, démarré au besoin), soit un **modèle llama-swap** (préchargé). Au démarrage, Fab-Dash écrit `LLM_PROFILE=<profil>` dans le `.env` du service puis lance `docker compose up -d`, ce qui recrée le conteneur si le profil a changé. Pendant que le service tourne, choisir un autre moteur remplace **Arrêter** par **Basculer**. Fab-Dash ne lit jamais le contenu des profils.

## 4. Journaux

Une zone de journal plein écran et un sélecteur de source : **actions** (journal horodaté de Fab-Dash), **llama-swap** (son API `/logs`, sinon `docker logs`), puis chaque service (et chaque variante) : les 120 dernières lignes de `docker compose logs`.

## 5. Onglets intégrés

Chaque onglet déclaré affiche l'interface web d'une application dans un cadre pleine hauteur. L'adresse est construite sur l'hôte utilisé dans le navigateur (`http://<hôte>:<port><chemin>`), ou donnée en entier (`url`). Le cadre n'est chargé qu'à la première ouverture puis conservé. Une barre propose **Recharger** et **Ouvrir dans un onglet ↗**.

Une application qui interdit l'affichage dans une autre page (en-tête `X-Frame-Options` ou `frame-ancestors`) reste vide. Deux solutions : cocher **Nouvel onglet** (l'onglet devient un simple lien, marqué ↗), ou la servir par un petit proxy (Caddy, par exemple) qui retire cette interdiction. Vérification :

```bash
curl -sI http://127.0.0.1:<port>/ | grep -iE 'x-frame-options|content-security-policy'   # rien = intégrable
```

## 6. Mises à jour (onglet Updates)

Un point dans le libellé résume l'état : rouge quand une mise à jour est disponible ou qu'un service doit être relancé, vert sinon.

- **Périmètre** : les images de tous les conteneurs de la machine, lancés ou arrêtés.
- **Fréquence** : une vérification auprès des registres au plus une fois par semaine (requête HEAD anonyme du digest, sans téléchargement ni quota Docker Hub), plus une vérification horaire des seules images apparues depuis.
- **Rafraîchir** relit l'état local et revérifie tout de suite au registre les images que vous venez de changer.
- **À relancer** : l'image a été téléchargée mais le conteneur tourne encore sur l'ancienne.
- **Un bloc par projet compose**, avec les **commandes à copier** : `docker compose pull`, relance seulement si le service tournait, nettoyage de l'ancienne image. Fab-Dash ne lance jamais ces commandes lui-même.
- **Images épinglées sur un tag daté ou versionné** (`unified-cuda-2026-12-04`, `0.2.27-cuda13`) : les tags plus récents de la même série sont signalés (même préfixe et même suffixe ; pour une version, même version majeure), avec les commandes pour changer de tag. Information seulement, non comptée dans le point rouge.
- **Images construites sur place** : Fab-Dash vérifie leurs sources : dépôts git du projet, images de base du `Dockerfile`, paquets npm installés globalement. Il propose `git pull`, une étiquette `:previous` pour revenir en arrière et `docker compose build --pull`.
- **Procédure propre à un service** : `update_steps` remplace les commandes standard, `update_repos` ajoute des dépôts à suivre, `build_env` place des variables devant `docker compose build`.

![Onglet Updates](img/updates.webp)

## 6 bis. Espace disque (onglet Disques)

Une analyse par nuit (heure réglable), ou à la demande avec **Analyser maintenant**. Un point rouge sur l'onglet signale un volume au-dessus du seuil d'alerte (85 % par défaut).

- **Volumes** (ceux de `disks`) : occupation, évolution sur 7 jours et, si elle augmente, nombre de jours estimé avant le seuil.
- **Répartition** de chaque volume entre les sous-dossiers des « dossiers détaillés » (`~` par défaut), Docker et le reste ; dossiers de modèles et Docker en couleur.
- **Fichiers de modèles** des dossiers déclarés : taille, dernier accès et état. **Orphelin** : aucun fichier de configuration ne cite le fichier, ni l'un de ses dossiers (le `config.yaml` de llama-swap et son dossier, les fichiers de configuration des dossiers des services et des modèles, les fichiers que vous ajoutez). **Doublon** : même contenu qu'un autre fichier (même taille, même début et même fin) ; un lien physique déjà en place n'est pas compté. Décochez « Signaler les orphelins » pour un dossier dont l'application gère elle-même les modèles (ComfyUI par exemple).
- **Plus gros dossiers**, avec leur évolution sur 7 jours. Les dossiers illisibles (droits) sont signalés et non comptés.
- **Docker** (`docker system df -v`) : images sans conteneur, images pendantes, volumes, cache de build. Une image citée par une ligne `image:` active d'un compose en service (`docker-compose.yml` ou `compose.yaml` des dossiers des services, de llama-swap et des sous-dossiers de `disk_scan.top_dirs`, hors commentaires et hors compose d'essai ou de sauvegarde ; tag figé d'un service arrêté) est gardée, ainsi que la plus récente des autres images d'un dépôt encore utilisé (retour arrière). Les volumes anonymes sans conteneur (restes d'anciens conteneurs) sont regroupés sur une ligne et proposés à `docker volume prune -f` ; les volumes nommés sans conteneur sont signalés mais jamais inclus dans les commandes.
- **Commandes à copier** : `rm -i` pour les orphelins, `ln -f` pour les doublons d'un même disque, `docker image rm`, `docker image prune -f`, `docker builder prune -f --filter until=168h`. Fab-Dash ne supprime rien lui-même.
- Tout se règle dans **Paramètres**, section **Onglet Disques** (clés `disk_scan.*`).

## 7. Aide

L'onglet Aide affiche `aide.md` s'il existe à côté d'`index.html` (votre propre texte : quel modèle pour quel travail, règles de la maison…), sinon l'aide livrée dans la langue choisie (`aide.fr.md`, `aide.en.md`, `aide.es.md`). Le fichier est relu à chaque ouverture de l'onglet : une modification s'affiche sans redémarrage.

Markdown reconnu : `## titre` (la première section en pleine largeur, les suivantes côte à côte), tableaux, listes, `**gras**` et `` `code` ``. Après chaque Bench, le débit mesuré est reporté automatiquement dans `aide.md`, dans la ligne de tableau dont la première cellule est exactement le nom du modèle (sauvegarde `aide.md.bak-auto`). Pour un service à variantes, la ligne visée porte le nom du service pour la première variante (« Strata »), le nom du service suivi de celui de la variante pour les autres (« Strata Qwen4 ») ; le champ `aide_row` d'une variante donne un autre nom.

**Valeurs remplies à l'affichage** : `aide.md` peut contenir des repères remplacés à chaque ouverture de l'onglet, sans modifier le fichier : `{{tps:CLÉ}}` affiche le débit du dernier Bench (`data/bench.json` ; CLÉ : modèle llama-swap, `strata`, `strata:qwen4`…), `{{fiab:CLÉ}}` et `{{v32:CLÉ}}` affichent un score de `data/bench-scores.json`, un fichier tenu à jour par vos propres bancs (`{"fiab": {"CLÉ": {"score": 49, "max": 51}}}`). Une valeur introuvable s'affiche « — ».

![Onglet Aide](img/help.webp)

## 8. Présentations

Quatre présentations, choisies dans la liste en haut à droite. Elles ne changent que l'apparence. Chaque navigateur garde la sienne (Néon par défaut).

| Présentation | Aspect |
|---|---|
| **Classique** | sobre, fond sombre, jauges à zones atténuées |
| **Néon** | fond bleu nuit, une couleur lumineuse par bloc, halos |
| **Technique · sombre** | banc de mesure : graphite mat, police à chasse fixe, ambre, grille d'oscilloscope, jauges et barres segmentées |
| **Technique · clair** | même dessin sur un gris « papier » doux pour les yeux |

<table>
<tr>
<td width="50%" align="center"><img src="img/theme-classic.webp" alt="Classique"><br><sub>Classique</sub></td>
<td width="50%" align="center"><img src="img/theme-neon.webp" alt="Néon"><br><sub>Néon</sub></td>
</tr>
<tr>
<td width="50%" align="center"><img src="img/theme-technical-dark.webp" alt="Technique · sombre"><br><sub>Technique · sombre</sub></td>
<td width="50%" align="center"><img src="img/theme-technical-light.webp" alt="Technique · clair"><br><sub>Technique · clair</sub></td>
</tr>
</table>

## 9. Langues

Interface en **français** (par défaut), **anglais** ou **espagnol** : textes de la page, messages du serveur, onglets Updates et Aide, dates. La langue se choisit dans Paramètres → Général → Langue (clé `lang`) et vaut pour tous les navigateurs. Le français est la langue source ; les traductions sont dans `locales/en.json` et `locales/es.json`.

## 10. Paramètres

Le bouton **Paramètres** (en haut à droite) ouvre la configuration complète en formulaires. La colonne de gauche liste les rubriques (et chaque service, qui s'édite sur sa propre page) ; la rubrique choisie occupe le reste de l'écran :

- **Général** : langue, nom affiché, sous-titre, adresse d'écoute, port, dossier des données (les trois derniers, marqués ↻, ne sont lus qu'au démarrage).
- **Disques affichés** : points de montage, dans l'ordre voulu.
- **llama-swap et bench** : URL (vide = désactivé), conteneur, dossier compose, fichier `config.yaml`, motifs des modèles annexes, prompt, longueur et nombre d'essais du bench.
- **Services** : les cases disposées comme le bloc Services du tableau de bord (lignes et colonnes) ; glissez une case à la souris (ou ← →) pour changer sa place, llama-swap compris (`llama_swap.order`). **Modifier** ouvre le formulaire du service (identifiant, nom, dossier compose, port, URL de santé, note, délai de démarrage, GPU). **+ Service** propose les **projets Docker Compose trouvés sur la machine** et pas encore déclarés. Sous chaque service : **+ Variante** ou **+ Moteur** (section 3) et des **Options avancées** (commandes de démarrage et d'arrêt, procédure de mise à jour…).
- **Onglets intégrés** : nom, port et chemin ou URL, case Nouvel onglet.
- **Onglet Disques** : analyse nocturne, heure, seuil d'alerte, dossiers détaillés, dossiers de modèles, fichiers où les modèles sont cités, Docker ([6 bis](#6-bis-espace-disque-onglet-disques)).
- **Éditer le JSON** bascule vers le fichier brut ; **Vérifier** contrôle sans enregistrer ; **Enregistrer** écrit `config.json`, garde la version précédente dans `config.json.bak-ui` et applique les changements aussitôt, sans redémarrage.

![Onglet Paramètres](img/guide/fr-settings.webp)

![Service à variantes dans les Paramètres](img/guide/fr-settings-variants.webp)

![Service à moteurs dans les Paramètres](img/guide/fr-settings-engines.webp)

L'enregistrement demande le mot de passe `DASH_SETTINGS_PASSWORD` du fichier `.env` (créé par `install.sh`), sauf si `DASH_SETTINGS_OPEN=1`. Sans l'un ni l'autre, l'onglet reste consultable mais n'enregistre pas.

## 11. Référence de configuration

`config.json` est fusionné avec les valeurs par défaut : seules les clés à changer sont utiles (les objets sont fusionnés clé par clé, les listes remplacées).

| Clé | Défaut | Rôle |
|---|---|---|
| `lang` | `fr` | `fr`, `en` ou `es` |
| `title` | `""` | nom en haut à gauche et dans l'onglet du navigateur (vide = nom de la machine) |
| `subtitle` | `""` | sous-titre sous le nom |
| `bind` | `127.0.0.1` | adresse d'écoute (`0.0.0.0` pour le réseau local) |
| `port` | `8095` | port HTTP |
| `data_dir` | `data/` à côté du script | bench, dernier modèle, état des mises à jour |
| `llama_swap.url` | `http://127.0.0.1:8080` | adresse de llama-swap ; vide = désactivé |
| `llama_swap.config` | `~/docker/llama-swap-config/config.yaml` | `config.yaml` lu pour le détail des modèles |
| `llama_swap.container` | `llama-swap` | conteneur dont on lit les journaux en secours |
| `llama_swap.order` | `0` | place de la case llama-swap dans le bloc Services (0 = première) |
| `llama_swap.dir` | `~/docker/llama-swap` | dossier compose, pour relancer llama-swap |
| `services` | `[]` | services Docker Compose (ci-dessous) |
| `disks` | `["/"]` | chemins, ou `{"path", "label"}` |
| `tabs` | llama-swap | onglets intégrés (ci-dessous) |
| `aux_models` | `embed`, `bge`, `whisper`, `rerank`, `tts`, `higgs` | motifs des modèles annexes (sans boutons) |
| `bench_prompt` | `""` | vide = texte par défaut dans la langue choisie |
| `bench_max_tokens` | `2000` | longueur demandée |
| `bench_runs` | `2` | nombre d'essais (le premier sert d'échauffement) |
| `disk_scan.enabled` | `true` | analyse de l'onglet Disques chaque nuit |
| `disk_scan.hour` | `3` | heure de l'analyse (0-23) |
| `disk_scan.alert` | `85` | seuil d'alerte d'un volume, en % |
| `disk_scan.top_dirs` | `["~"]` | dossiers dont chaque sous-dossier est mesuré |
| `disk_scan.model_dirs` | `[]` | dossiers de modèles : `{"path", "label", "orphans"}` (`orphans` : signaler les fichiers cités nulle part, `true` par défaut) |
| `disk_scan.ref_files` | `[]` | fichiers où les modèles sont cités, en plus des fichiers trouvés automatiquement ; leurs lignes `image:` actives gardent aussi des images Docker (ex. un compose de référence à conserver) |
| `disk_scan.min_mb` | `100` | taille minimale d'un fichier de modèle (Mo) |
| `disk_scan.docker` | `true` | analyser Docker |

**Champs d'un service** :

| Champ | Rôle |
|---|---|
| `id`, `name` | identifiant unique, nom affiché (obligatoires) |
| `dir` | dossier du `docker-compose.yml` (obligatoire, `~` accepté) |
| `port` | port du lien ↗ |
| `health` | URL qui dit si le service est prêt (code < 500 ; un JSON avec `"loaded": false` compte comme pas prêt) |
| `gpu` | `true` : le service entre dans le mode exclusif |
| `note` | texte secondaire de la case |
| `start_timeout` | attente maximale de l'état prêt (300 s par défaut) |
| `compose_service`, `compose_profiles` | viser un seul service d'un projet qui en contient plusieurs ; activer des profils compose |
| `variants` | variantes : `id`, `name`, `compose_service`, `compose_profiles`, `port`, `health`, `note`, `ctx`, `vision`, `draft`, `bench_model`, `aide_row` |
| `engines` | moteurs : `id`, `name`, `profile`, et `service` ou `model` |
| `bench_model` | modèle (côté llama-swap) mesuré par le bouton Bench de la case |
| `includes` | services pilotés avec celui-ci (le mode exclusif ne les arrête pas entre eux) |
| `start_cmd`, `stop_cmd` | commandes de remplacement (liste d'arguments, ou chaîne lancée par `bash -lc` dans `dir`) |
| `update_steps`, `update_note`, `update_repos`, `update_replace`, `build_env` | procédure de mise à jour propre au service (section 6) |
| `update_hold` | services compose dont le tag épinglé ne change qu'à la main (par exemple après vos propres tests) : l'onglet Updates affiche la version plus récente, mais ses commandes n'y touchent pas |
| `web` | `false` si le service n'a pas de page web : pas de bouton « Ouvrir » (défaut `true`) |

**Champs d'un onglet** : `id`, `name`, `port` et `path` (sur l'hôte du navigateur) ou `url` complète, `external` (`true` = lien vers un nouvel onglet).

**Variables d'environnement** (fichier `.env`, lu au démarrage) :

| Variable | Rôle |
|---|---|
| `DASH_PASSWORD` | mot de passe de toute la page (HTTP Basic, nom d'utilisateur libre) |
| `DASH_ALLOW_OPEN=1` | autorise l'écoute sur le réseau sans `DASH_PASSWORD` |
| `DASH_SETTINGS_PASSWORD` | mot de passe d'enregistrement des Paramètres |
| `DASH_SETTINGS_OPEN=1` | enregistrement des Paramètres sans mot de passe |
| `LLAMA_SWAP_KEY` | clé API de llama-swap, si elle est activée |
| `DASH_CONFIG` | autre chemin pour `config.json` |

## 12. Fonctionnement interne

```
Navigateur ── HTTP ──► fabdash.py ──┬─► nvidia-smi        (GPU, processus)
(index.html)  1 s / 4 s             ├─► /proc, /sys        (CPU, RAM, disques, températures)
                                    ├─► llama-swap (HTTP)  (modèles, chargement, journaux)
                                    └─► docker compose     (services, mises à jour)
Navigateur ── iframe ──► applications intégrées (en direct, sans passer par fabdash.py)
```

- Un seul processus Python, serveur HTTP multi-thread, sans base de données : l'état est lu à la demande et mis en cache quelques secondes ; l'historique des courbes (300 échantillons) est en mémoire.
- **Métriques** : un échantillon par seconde, seulement si une page a demandé des métriques dans les 30 dernières secondes. GPU par `nvidia-smi --query-gpu`, processus par `--query-compute-apps` (conteneur retrouvé dans `/proc/<pid>/cgroup`), CPU par `/proc/stat`, RAM par `/proc/meminfo`, débits par `/proc/diskstats` et `/proc/vmstat`.
- **llama-swap** : `/v1/models`, `/running`, `/upstream/<id>/health` (chargement), `/api/models/unload` (déchargement), `/logs`, `/v1/chat/completions` (bench) ; le `config.yaml` est lu sans bibliothèque YAML pour le fichier, le contexte, la répartition, la vision et le draft de chaque modèle.
- **Services** : `docker compose ps --all --format json` dans le dossier (avec `--profile` et le service visé si besoin), `docker compose up -d` / `stop`, ou les commandes de la configuration.
- **Actions** : une seule à la fois (réponse `409` sinon), dans un thread ; la page suit leur avancement par `/api/state`.

**API** (JSON) :

| Route | Rôle |
|---|---|
| `GET /api/state` | état complet : nom, langue, action en cours, journal, llama-swap, services (avec variantes et moteurs), disques, onglets |
| `GET /api/metrics?since=<t>` | dernier échantillon, processus GPU, historique depuis `t` |
| `GET /api/updates`, `POST /api/updates/refresh` | état des mises à jour |
| `GET /api/disks`, `POST /api/disks/scan` | espace disque, analyse à la demande |
| `GET /api/config`, `POST /api/config` | lire, vérifier (`"check": true`) ou enregistrer la configuration |
| `GET /api/compose-projects` | projets Docker Compose de la machine |
| `GET /api/logs?src=<source>` | journaux |
| `POST /api/load`, `/api/unload`, `/api/bench`, `/api/free` | modèles, bench, libération des GPU |
| `POST /api/svc/start`, `/api/svc/stop` | services (`service`, et `engine` ou `variant`) |
| `POST /api/cancel`, `/api/dismiss` | annuler l'action, effacer l'erreur |

## 13. Sécurité

- Par défaut, écoute sur `127.0.0.1` seulement. Hors boucle locale, Fab-Dash refuse de démarrer sans `DASH_PASSWORD`, sauf `DASH_ALLOW_OPEN=1` (page ouverte sur un réseau de confiance).
- Le compte qui fait tourner Fab-Dash est dans le groupe `docker`, ce qui équivaut à un accès root. Comme un service peut déclarer ses propres commandes, l'enregistrement des Paramètres exige `DASH_SETTINGS_PASSWORD` (pause croissante après chaque erreur).
- Requêtes POST : en-tête `X-Requested-With: fab-dash` obligatoire (protection CSRF), corps limité (10 Ko, 64 Ko pour la configuration), identifiants vérifiés ; aucune valeur venant du navigateur n'atteint un shell.
- Politique de sécurité du contenu (CSP) stricte sur la page, pas de ressource externe.
- Pas de TLS : n'exposez jamais Fab-Dash sur Internet ; à distance, passez par un VPN ou un tunnel.

## 14. Installation, mise à jour, dépannage

**Installation** :

```bash
git clone https://github.com/Vidub2001/Fab-Dash.git ~/fab-dash
cd ~/fab-dash
./install.sh
```

`install.sh` crée `config.json` (à partir de `config.example.json`), un `.env` avec un mot de passe aléatoire pour les Paramètres (affiché une seule fois) et le service systemd `fab-dash` sous votre compte. Ouvrez ensuite <http://127.0.0.1:8095>, puis Paramètres pour déclarer vos services, disques et onglets. Pour ouvrir la page au réseau local : `"bind": "0.0.0.0"`, `DASH_PASSWORD` (ou `DASH_ALLOW_OPEN=1`) et, si le pare-feu est actif, `sudo ufw allow from 192.168.1.0/24 to any port 8095 proto tcp`.

**Mise à jour** : `git pull`, puis `sudo systemctl restart fab-dash`. Une modification d'`index.html` ou d'`aide.md` seule demande juste de recharger la page.

**Dépannage** :

| Symptôme | Cause probable | Action |
|---|---|---|
| « nvidia-smi indisponible » | `nvidia-smi` absent du `PATH` du service, ou pilote en panne | lancer `nvidia-smi` avec le même compte |
| « llama-swap injoignable » | URL ou clé incorrecte, conteneur arrêté | `curl <url>/v1/models` ; vérifier `LLAMA_SWAP_KEY` |
| Alerte « GPU vides » | le conteneur a perdu l'accès aux GPU (après un `systemctl daemon-reload` avec le pilote cgroup `systemd` de Docker) | `docker compose up -d --force-recreate` ; durable : `"exec-opts": ["native.cgroupdriver=cgroupfs"]` dans `/etc/docker/daemon.json` |
| Service « dossier introuvable » ou « erreur docker » | `dir` incorrect, ou `docker compose` en échec | `docker compose ps` dans le dossier, avec le même compte |
| Onglet intégré vide | l'application interdit l'iframe | section 5 |
| Paramètres : « enregistrement désactivé » | ni `DASH_SETTINGS_PASSWORD` ni `DASH_SETTINGS_OPEN` | ajouter l'un des deux au `.env`, puis `sudo systemctl restart fab-dash` |
| Le service ne démarre plus | configuration invalide (identifiant en double, moteur ou variante incorrects) | `journalctl -u fab-dash -n 20 --no-pager` |

**Pilote NVIDIA mis à jour, pas encore chargé** : après une mise à jour du pilote par apt, `nvidia-smi` répond « Driver/library version mismatch » jusqu'au prochain redémarrage (le noyau garde l'ancien module). Fab-Dash l'affiche dans le bloc État GPU avec les deux versions et propose de redémarrer. Pour avoir le bouton **Redémarrer la machine** (proposé seulement dans ce cas), autorisez votre compte à lancer `systemctl reboot` par sudo, sans mot de passe et pour cette seule commande :

```bash
printf '%s\n' "$USER ALL=(root) NOPASSWD: /usr/bin/systemctl reboot" > /tmp/fab-dash-reboot
sudo visudo -cf /tmp/fab-dash-reboot && sudo install -m 0440 -o root -g root /tmp/fab-dash-reboot /etc/sudoers.d/fab-dash-reboot
sudo -l | grep reboot   # doit afficher : (root) NOPASSWD: /usr/bin/systemctl reboot
```

Sans cette règle, le bouton répond que le redémarrage n'est pas autorisé et Fab-Dash donne la commande `sudo reboot` à copier. Pour éviter que les mises à jour automatiques changent le pilote : `Unattended-Upgrade::Package-Blacklist { "nvidia-"; "libnvidia-"; };` dans un fichier de `/etc/apt/apt.conf.d/`.

**Limites** : GPU NVIDIA et Linux seulement ; une action à la fois ; pas prévu pour plusieurs personnes qui pilotent en même temps ; les points d'API de llama-swap utilisés sont ceux de sa documentation actuelle.
