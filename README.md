# pab7

Assistant personnel en ligne de commande, qui tourne en local avec [Ollama](https://ollama.com). Prévu pour macOS, sans dépendance Python.

## Installation

```sh
brew install ollama
ollama serve                # dans un autre terminal, le temps du téléchargement
ollama pull qwen3.8:27b     # 18 Go, prévu pour 32 Go de RAM
mkdir -p ~/.local/bin
ln -s "$PWD/pab7.py" ~/.local/bin/pab7
```

`~/.local/bin` doit être dans le `PATH`. Ensuite, `pab7` démarre Ollama tout seul si besoin.

## Utilisation

```sh
pab7                              # conversation, dans le dossier courant
pab7 "Explique-moi le DNS"        # une réponse, puis quitte
cat notes.txt | pab7 "Résume"     # avec l'entrée standard
```

Dans la conversation : `/nouveau`, `/notes`, `/reflexion`, `/aide`, `/quitter`. `Ctrl-C` interrompt une réponse.

## Ce qu'il peut faire

| Action | Confirmation |
|---|---|
| Lister, lire et chercher dans le dossier personnel | non |
| Lire hors du dossier personnel | oui |
| Créer ou modifier un fichier | oui, avec le diff ; l'ancienne version va dans `sauvegardes/` |
| Exécuter une commande | oui ; il faut taper « oui » si elle est repérée comme risquée |
| Ajouter une note dans `memoire/notes.md` | non |

## Limites de la protection

- Les secrets sont reconnus à leur **nom ou emplacement** (`.env`, `.ssh`, `*.pem`, « password »…). Un mot de passe dans un fichier au nom banal n'est pas détecté.
- Les commandes tournent dans le bac à sable de macOS, sans ces fichiers ni réseau. Elles peuvent quand même modifier ou supprimer tes autres fichiers : lis-les avant d'accepter. Elles ne créent pas de sauvegarde.
- La détection des commandes risquées est une aide, pas une garantie.

## Réglages

- `config.json` : modèle, taille du contexte, réflexion, durée de maintien du modèle en mémoire, réseau pour les commandes.
- `prompt.md` : les consignes de l'assistant.

`memoire/` et `sauvegardes/` ne sont pas versionnés.

## Documentation

- [Le modèle local](docs/modele.md) : caractéristiques, réglages, confidentialité, limites, changement de modèle.

## Tests

```sh
python3 -m unittest
```
