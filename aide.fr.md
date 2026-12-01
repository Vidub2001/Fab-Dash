## Prise en main

| Bloc | À quoi il sert | Bon à savoir |
|---|---|---|
| **État GPU** | Occupation des cartes et bouton **Libérer les GPU** | Décharge le modèle et arrête tous les services GPU |
| **Services** | Démarrer, arrêter et ouvrir vos services Docker Compose | Ajoutez-les dans ⚙ **Paramètres** ; les projets présents sur la machine y sont proposés |
| **Cartes GPU et machine** | Charge, VRAM, température, puissance, CPU, RAM, disques, débits | Courbes sur 2 minutes, rafraîchies chaque seconde |
| **LLM · llama-swap** | Charger, décharger et mesurer (**Bench**) les modèles de llama-swap | Laissez l'URL vide dans les Paramètres si vous n'utilisez pas llama-swap |
| **Updates** | Mises à jour des images Docker, une fois par semaine | fab-dash affiche les commandes, il ne les lance jamais |

## Mode exclusif

- Coché : charger un modèle arrête d'abord les services GPU, et démarrer un service GPU décharge le modèle.
- Décoché : rien n'est arrêté, à vous de vérifier que la VRAM suffit.
- Un service compte comme service GPU si la case **GPU (mode exclusif)** est cochée dans ses paramètres.

## Bon usage

- Toute action se confirme par un second clic (4 s pour confirmer).
- Une seule action à la fois ; **Annuler** l'interrompt.
- Les journaux de chaque service sont dans l'onglet **Journaux**.
- Ce texte est le fichier `aide.fr.md` : créez un `aide.md` à côté de `index.html` pour écrire votre propre aide (il est relu à chaque ouverture de l'onglet).
