<div align="center">

<img src="docs/img/icon.png" width="96" height="96" alt="">

# Fab-Dash

**Une seule page web pour votre machine d'IA locale : GPU, modèles llama-swap et services Docker.**<br>
Un seul fichier Python sans dépendance, une interface en français, en anglais et en espagnol.

[![Licence : GPL-3.0-or-later](https://img.shields.io/badge/licence-GPL--3.0--or--later-3cc48a)](LICENSE)
![Python 3.9+](https://img.shields.io/badge/Python-3.9%2B%20·%20stdlib%20seule-3776ab)
![Linux | NVIDIA](https://img.shields.io/badge/plateforme-Linux%20·%20NVIDIA-0b2545)
![Docker Compose](https://img.shields.io/badge/Docker-Compose-2496ed)

[Démarrer](#démarrer) · [Configuration](#configuration) · [Sécurité](#sécurité) · [Contribuer](#contribuer) · [Guide complet](docs/GUIDE.fr.md)

**Français** · [English](README.md) · [Español](README.es.md)

<br>

<picture><source media="(prefers-color-scheme: dark)" srcset="docs/img/theme-neon.webp"><img src="docs/img/theme-technical-light.webp" alt="Fab-Dash : état des GPU, services, cartes GPU et machine, modèles llama-swap" width="100%"></picture>

</div>

## Pourquoi Fab-Dash

- **Tout sur un écran.** Charge, VRAM, température et puissance de chaque GPU NVIDIA, CPU par thread, RAM, swap, disques et leurs débits, avec des courbes sur 2 minutes rafraîchies chaque seconde.
- **Vos modèles en un clic.** Charger, décharger et mesurer (bench) les modèles de [llama-swap](https://github.com/mostlygeek/llama-swap) ; le débit mesuré (tok/s) est conservé entre les redémarrages.
- **Vos services Docker sous la main.** Démarrer, arrêter et ouvrir vos projets Docker Compose. Le **mode exclusif** libère les GPU avant qu'un modèle ou un service GPU démarre : deux gros travaux ne se disputent jamais la VRAM.
- **Des mises à jour sans surprise.** Une fois par semaine, Fab-Dash compare vos images Docker avec leur registre (et vérifie les dépôts git et paquets npm des images construites sur place), puis affiche les commandes exactes à lancer. Il ne les lance jamais à votre place.
- **L'espace disque à l'œil.** Une analyse chaque nuit montre l'évolution de chaque volume et quand il atteindra le seuil d'alerte, les plus gros dossiers, les fichiers de modèles cités par aucune configuration (orphelins) ou présents en double, et les images, volumes et cache Docker récupérables, avec les commandes à copier.
- **Réglable depuis la page.** L'onglet ⚙ Paramètres modifie `config.json` par des formulaires, propose les projets Compose déjà présents sur la machine et applique les changements sans redémarrage.
- **Léger et privé.** Pas de base de données, pas de télémétrie, aucun appel extérieur sauf la vérification hebdomadaire des registres. Vos autres applications web peuvent s'intégrer en onglets.

## Quatre présentations

<table>
<tr>
<td width="50%" align="center"><img src="docs/img/theme-classic.webp" alt="Présentation Classique"><br><sub>Classique</sub></td>
<td width="50%" align="center"><img src="docs/img/theme-neon.webp" alt="Présentation Néon"><br><sub>Néon</sub></td>
</tr>
<tr>
<td width="50%" align="center"><img src="docs/img/theme-technical-dark.webp" alt="Présentation Technique, sombre"><br><sub>Technique · sombre</sub></td>
<td width="50%" align="center"><img src="docs/img/theme-technical-light.webp" alt="Présentation Technique, claire"><br><sub>Technique · clair</sub></td>
</tr>
</table>

La présentation se choisit en haut à droite de la page ; chaque navigateur garde la sienne.

<table>
<tr>
<td width="33%" align="center"><img src="docs/img/settings.webp" alt="Onglet Paramètres"><br><sub>Paramètres</sub></td>
<td width="33%" align="center"><img src="docs/img/updates.webp" alt="Onglet Updates"><br><sub>Updates</sub></td>
<td width="33%" align="center"><img src="docs/img/help.webp" alt="Onglet Aide"><br><sub>Aide</sub></td>
</tr>
</table>

## Fonctions

<details>
<summary><strong>Liste complète</strong></summary>

**Supervision**
- Une carte par GPU NVIDIA : jauge de charge, VRAM, température, puissance, courbes de charge et de VRAM, processus qui utilisent la carte (avec leur conteneur Docker).
- Carte machine : jauge et température du CPU, charge moyenne, une barre par thread, RAM, swap, disques (occupation, débits en lecture et en écriture), échanges de swap.
- Alerte quand un modèle est chargé mais que les GPU sont presque vides (modèle qui tourne sur le CPU par erreur).
- Mesures seulement quand un navigateur est ouvert : aucun appel à `nvidia-smi` quand personne ne regarde.

**llama-swap**
- Modèles de chat en cartes (fichier, contexte, répartition, badges vision et draft, dernier débit mesuré), modèles annexes (embeddings, voix) sur une ligne.
- Charger, décharger, **Bench** : une réponse longue, un essai d'échauffement puis l'essai mesuré ; résultats gardés dans `data/` avec un historique et un rapport Markdown.
- Facultatif : laissez l'URL de llama-swap vide et le bloc disparaît.

**Services**
- Démarrer, arrêter, ouvrir (↗) n'importe quel projet Docker Compose ; URL de santé pour savoir quand il est prêt.
- Mode exclusif pour les services GPU ; services qui en pilotent d'autres ; services à plusieurs moteurs.
- Journaux de Fab-Dash, de llama-swap et de chaque service dans l'onglet **Journaux**.

**Mises à jour**
- Vérification hebdomadaire de chaque image (requête HEAD anonyme, sans téléchargement ni quota Docker Hub), vérification horaire des images apparues depuis.
- Images construites sur place : dépôts git, image de base et paquets npm du build.
- Images épinglées sur un tag daté ou versionné : les tags plus récents de la même série sont signalés.
- **Rafraîchir** revérifie tout de suite les seules images que vous venez de mettre à jour.
- Commandes prêtes à copier : pull, relance seulement si le service tournait, nettoyage de l'ancienne image.

**Interface**
- Onglet Paramètres en formulaires ou en JSON, vérification avant enregistrement, mot de passe par défaut.
- Onglets intégrés pour vos autres applications web (ou liens qui ouvrent un nouvel onglet du navigateur).
- Confirmation en deux clics pour chaque action, une action à la fois, **Annuler** à tout moment.
- Quatre présentations, trois langues, tient sur un écran de 1920 × 1000 sans défilement.

</details>

## Prérequis

- Linux avec Python 3.9 ou plus récent (bibliothèque standard seulement, rien à installer avec pip).
- Des GPU NVIDIA et `nvidia-smi` pour les cartes GPU (le reste fonctionne sans).
- Docker avec le plugin Compose pour les services et les mises à jour ; le compte qui fait tourner Fab-Dash doit être dans le groupe `docker`.
- [llama-swap](https://github.com/mostlygeek/llama-swap), facultatif.

## Démarrer

```bash
git clone https://github.com/Vidub2001/Fab-Dash.git ~/fab-dash
cd ~/fab-dash
./install.sh
```

`install.sh` crée `config.json` à partir de `config.example.json`, un fichier `.env` avec un mot de passe aléatoire pour l'onglet Paramètres (affiché une seule fois) et un service systemd `fab-dash` qui tourne sous votre compte. Ouvrez ensuite <http://127.0.0.1:8095>.

Sans systemd, pour un essai rapide :

```bash
cp config.example.json config.json
DASH_SETTINGS_OPEN=1 python3 fabdash.py
```

Pour mettre Fab-Dash à jour : `git pull`, puis `sudo systemctl restart fab-dash` (une modification d'`index.html` seul demande juste de recharger la page).

## Configuration

Le [guide complet](docs/GUIDE.fr.md) détaille chaque fonction, chaque clé et l'API.

Tout se règle dans l'onglet ⚙ **Paramètres** : il écrit `config.json`, garde la version précédente dans `config.json.bak-ui` et applique les changements aussitôt (sauf `bind`, `port` et `data_dir`, lus au démarrage).

| Clé | Défaut | Rôle |
|---|---|---|
| `lang` | `fr` | `fr`, `en` ou `es` : interface, messages et onglet Aide |
| `title`, `subtitle` | nom de la machine, aucun | nom et sous-titre en haut à gauche |
| `bind`, `port` | `127.0.0.1`, `8095` | adresse et port d'écoute |
| `llama_swap.url` | `http://127.0.0.1:8080` | adresse de llama-swap ; vide = pas de bloc LLM |
| `llama_swap.config`, `.container`, `.dir` | | `config.yaml` lu pour le détail des modèles, nom du conteneur, dossier compose |
| `services` | `[]` | services Docker Compose : `id`, `name`, `dir`, `port`, `health`, `gpu`, `start_timeout`… ; `compose_service` et `compose_profiles` pour viser un service d'un projet qui en contient plusieurs ; `variants` pour un menu dans la case qui lance l'un ou l'autre service compose (par exemple deux modèles d'un même moteur), chacune affichée en carte dans un bloc à part avec sa taille de contexte (`ctx`, ou la variable `CONTEXT` du service compose) |
| `disks` | `["/"]` | points de montage affichés dans la carte machine |
| `tabs` | llama-swap | applications web intégrées : `id`, `name`, `port` + `path` ou `url`, `external` |
| `aux_models` | embed, bge, whisper… | motifs des modèles annexes (sans boutons) |
| `bench_prompt`, `bench_max_tokens`, `bench_runs` | | réglages du bench |

Variables d'environnement, dans `.env` (lues au démarrage) :

| Variable | Rôle |
|---|---|
| `DASH_PASSWORD` | mot de passe de toute la page (HTTP Basic, nom d'utilisateur libre) |
| `DASH_ALLOW_OPEN=1` | autorise l'écoute sur le réseau sans `DASH_PASSWORD` |
| `DASH_SETTINGS_PASSWORD` | mot de passe demandé pour enregistrer dans l'onglet Paramètres |
| `DASH_SETTINGS_OPEN=1` | enregistre dans l'onglet Paramètres sans mot de passe |
| `LLAMA_SWAP_KEY` | clé API de llama-swap, si elle est activée |

L'onglet Aide affiche `aide.<langue>.md` ; placez votre propre `aide.md` à côté d'`index.html` pour le remplacer (il est relu à chaque ouverture de l'onglet).

## Sécurité

- Par défaut, Fab-Dash n'écoute que sur `127.0.0.1`. Pour l'ouvrir à votre réseau (`"bind": "0.0.0.0"`), définissez `DASH_PASSWORD`, ou `DASH_ALLOW_OPEN=1` si vous acceptez une page ouverte sur un réseau de confiance.
- Le compte qui fait tourner Fab-Dash est dans le groupe `docker`, ce qui équivaut à un accès root. Un service peut déclarer ses propres commandes (`start_cmd`, `stop_cmd`, `update_steps`) : c'est pourquoi l'enregistrement des paramètres exige `DASH_SETTINGS_PASSWORD`, sauf si vous définissez `DASH_SETTINGS_OPEN=1`.
- Pas de TLS : les mots de passe circulent en clair en HTTP. N'exposez jamais Fab-Dash sur Internet ; pour un accès à distance, passez par un VPN ou un tunnel.
- Les requêtes POST exigent un en-tête `X-Requested-With` (protection CSRF), la taille des corps est limitée, et aucune valeur venant du navigateur n'atteint un shell.

## Organisation du projet

| Fichier | Rôle |
|---|---|
| `fabdash.py` | serveur : métriques, llama-swap, Docker Compose, mises à jour, API HTTP |
| `index.html` | toute l'interface (HTML, CSS et JavaScript, sans CDN) |
| `locales/en.json`, `locales/es.json` | traductions (le français est la langue source) |
| `aide.fr.md`, `aide.en.md`, `aide.es.md` | onglet Aide |
| `config.example.json` | exemple de configuration |
| `fab-dash.service`, `install.sh` | service systemd et installeur |

## Limites connues

- GPU NVIDIA seulement (`nvidia-smi`) ; les cartes AMD et Intel ne sont pas encore mesurées.
- Linux seulement (`/proc` et `/sys` sont lus directement).
- Les points d'API de llama-swap utilisés (`/running`, `/upstream/<id>/health`, `/unload`, `/logs`) sont ceux de sa documentation actuelle.
- Une action à la fois ; la page n'est pas prévue pour plusieurs personnes qui pilotent la machine en même temps.

## Contribuer

Les tickets et les pull requests sont bienvenus. Le français est la langue source : les messages du serveur passent par `_("…")` dans `fabdash.py`, avec leurs entrées dans la section `server` de `locales/en.json` et `locales/es.json` ; les textes de l'interface sont traduits à partir de la section `ui` des mêmes fichiers.

## Développement avec l'IA

Fab-Dash est développé avec une aide importante de l'IA générative : une grande partie du code et de la documentation est écrite avec Claude (Anthropic). Le mainteneur décide de ce qui est construit, relit et teste chaque changement sur sa propre machine avant de le publier, et répond du résultat.

## Remerciements

Inspiré de [RigUp](https://github.com/guscanales/rigup), de guscanales (MIT). Construit autour de [llama-swap](https://github.com/mostlygeek/llama-swap), de mostlygeek.

## Crédits

Icône de l'application : [« Deep Learning » d'Icons8](https://icons8.com/icons/set/deep-learning--style-stickers), utilisée selon la [licence gratuite d'Icons8](https://icons8.com/license) (lien d'attribution).

## Auteur

Fab-Dash est développé par Fabrice Joffre : [joffre.me](https://joffre.me).

## Licence

Fab-Dash est un logiciel libre, publié sous la licence publique générale GNU, version 3 ou (à votre choix) toute version ultérieure : voir [LICENSE](LICENSE). L'icône n'est pas couverte par cette licence (voir Crédits).
