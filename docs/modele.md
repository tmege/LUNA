# Le modèle local

pab7 utilise **Qwen3.8-27B**, publié par Qwen (Alibaba) et exécuté par Ollama sur ta machine.

## Fiche

| | |
|---|---|
| Nom dans Ollama | `qwen3.8:27b` |
| Taille | 27 milliards de paramètres, 18 Go sur le disque |
| Licence | Apache 2.0 (usage commercial permis) |
| Contexte maximal du modèle | 262 144 jetons |
| Contexte utilisé par pab7 | 32 768 jetons |
| Capacités | texte, images, appel d'outils, réflexion |
| Date limite des connaissances | non publiée |
| Langues | non précisées sur la fiche |

## Images et PDF

- **Images** (PNG, JPEG, HEIC, WebP, GIF, TIFF, BMP) : réduites à 1 280 pixels avant lecture, soit environ 1 000 jetons et 15 à 20 s. Un très petit texte peut devenir illisible : recadre l'image.
- **PDF avec du texte** : le texte est extrait, page par page.
- **PDF scannés** : les pages sont montrées au modèle comme des images, 3 au maximum à la fois.
- Les PDF protégés par mot de passe ne sont pas lus.
- Tout est traité sur ton Mac. Les images lues sont enregistrées avec la conversation, dans `memory/sessions/`.

Le modèle peut mal lire un chiffre : vérifie les montants importants.

Sources : [fiche de Qwen](https://huggingface.co/Qwen/Qwen3.8-27B), [page Ollama](https://ollama.com/library/qwen3.8), consultées le 14 décembre 2026.

## Pourquoi celui-ci

La machine visée est un Mac M2 Pro avec 32 Go de mémoire, partagée entre le système et le modèle.

| Modèle | Taille | Verdict |
|---|---|---|
| `qwen3.8:27b` | 18 Go | retenu : récent, appelle des outils, laisse de la mémoire au reste |
| `qwen3.6:35b` | 23 Go | possible, mais plus ancien et peu de marge |
| `qwen4:35b` | 36 Go | trop gros |

Ce choix repose sur la taille et les capacités annoncées, pas sur un comparatif de qualité.

## Comment ça marche

1. `pab7` vérifie qu'Ollama répond sur `127.0.0.1:11434`, et le démarre sinon.
2. Il envoie les consignes (`prompt.md`), puis un premier échange avec la date, le dossier et tes notes. Ta question prolonge cet échange : Ollama n'a donc rien à relire.
3. Le modèle répond, ou demande un outil. pab7 demande ton accord si nécessaire, exécute, puis renvoie le résultat.
4. Cela se répète jusqu'à la réponse, avec 25 étapes au maximum.

Le modèle n'agit jamais directement : c'est `tools.py` qui applique les règles de sécurité.

## Confidentialité

- Le modèle tourne sur ton Mac. pab7 ne contacte que `127.0.0.1`.
- Quand pab7 démarre Ollama, il désactive ses fonctions cloud (`OLLAMA_NO_CLOUD=1`). Si tu lances Ollama autrement, ce réglage ne s'applique pas.
- Internet sert seulement à installer Ollama et à télécharger un modèle.
- Les conversations sont enregistrées sur ton Mac, dans `memory/sessions/`, pour pouvoir les reprendre. Elles contiennent aussi le contenu des fichiers lus. Elles ne sont ni chiffrées, ni envoyées sur GitHub, et tu peux supprimer ces fichiers quand tu veux.

## Réglages

Dans `config.json` :

| Clé | Défaut | Effet |
|---|---|---|
| `model` | `qwen3.8:27b` | modèle Ollama utilisé |
| `context` | `32768` | plus grand : conversations plus longues, mais plus de mémoire |
| `think` | `false` | `true` : le modèle raisonne avant de répondre, plus lentement |
| `keep_alive` | `"2h"` | délai avant de libérer la mémoire ; `"0"` pour tout de suite |
| `command_network` | `false` | `true` : les commandes acceptées ont accès au réseau |

`/think` change ce réglage pour la session en cours.

pab7 reprend les valeurs conseillées par Qwen :

| Mode | temperature | top_p | top_k |
|---|---|---|---|
| Sans réflexion | 0.7 | 0.8 | 20 |
| Avec réflexion | 1.0 | 0.95 | 20 |

Qwen conseille aussi `presence_penalty` à 1.5 sans réflexion. pab7 ne l'applique pas : Qwen signale qu'une valeur élevée peut mélanger les langues, et elle gêne la recopie exacte d'un texte.

## Mesures sur cette machine

Mac M2 Pro, 32 Go, Ollama 0.40.22, contexte de 32 768 jetons, le 14 décembre 2026. Quelques essais seulement : ce sont des ordres de grandeur.

| Mesure | Résultat |
|---|---|
| Première réponse, modèle non chargé | 10 à 60 s, le plus souvent 30 à 55 s |
| Premier mot d'une réponse, une fois PAB7 ouvert | environ 0,7 s |
| Ouverture, modèle déjà chargé | 1 à 6 s |
| Voix : de la fin de ta phrase à la réponse parlée | environ 2,5 s (voix de synthèse en test) |
| Texte de 200 mots, sans réflexion | 35 à 45 s |
| Vitesse d'écriture, sans réflexion | environ 9 à 13 jetons/s |
| Vitesse d'écriture, avec réflexion (un seul essai) | environ 20 jetons/s, mais bien plus de jetons à produire |
| Image de 2 400 pixels, réduite à 1 280 | 17 à 24 s, contre 58 s sans réduction |
| Lecture d'un texte nouveau | 79 jetons/s (3 essais de 3 000 jetons) |
| Mémoire occupée par le modèle | 18 à 19 Go, entièrement sur le GPU |

En conversation, pab7 charge le modèle dès l'ouverture, pendant que tu écris. Un compteur affiche l'attente.

Choix entre répondre et utiliser un outil : 26 essais corrects sur 26, sur 9 types de demandes en français.

## Limites

- **Calculs :** il peut annoncer un total faux comme exact (voir le README). Contrôle tous les montants.

- Il peut se tromper ou inventer avec assurance : vérifie ce qui compte.
- Il n'a pas accès à internet et ignore l'actualité récente.
- Quand la conversation dépasse environ 70 % du contexte, pab7 abrège puis retire les échanges les plus anciens. `/compact` les résume à la place. Pour changer de sujet, utilise `/clear`.
- Un fichier peut contenir un texte qui cherche à manipuler le modèle. Les confirmations sont là pour ça : lis-les.

## Changer de modèle

```sh
ollama pull NOM          # télécharger
ollama list              # voir les modèles installés
ollama rm qwen3.8:27b    # supprimer l'ancien, libère 18 Go
```

Mets ensuite `NOM` dans `config.json`. Le modèle doit porter l'étiquette « tools » sur ollama.com, et tenir dans environ 20 Go sur un Mac de 32 Go.

## Dépannage

| Problème | Solution |
|---|---|
| « Model not found » | `ollama pull qwen3.8:27b` |
| « Ollama is not responding » | lancer `ollama serve` et lire l'erreur |
| Premier message lent | normal : le modèle se charge en mémoire |
| Mac qui rame | baisser `context`, ou prendre un modèle plus petit |
| Libérer la mémoire maintenant | `ollama stop qwen3.8:27b` |
| Voir ce qui est chargé | `ollama ps` |
