# PAB7

Assistant personnel dans le terminal, sur le modèle de Claude Code, mais qui tourne en local avec [Ollama](https://ollama.com). Prévu pour macOS. Interface en anglais, réponses dans ta langue.

## Installation

Il faut [Homebrew](https://brew.sh) et [uv](https://docs.astral.sh/uv/).

```sh
brew install ollama
ollama serve                # dans un autre terminal, le temps du téléchargement
ollama pull qwen3.8:27b     # 18 Go, prévu pour 32 Go de RAM
uv venv --python 3.13 .venv
uv pip install --python .venv/bin/python -r requirements.txt
mkdir -p ~/.local/bin
ln -s "$PWD/bin/pab7" ~/.local/bin/pab7
```

`~/.local/bin` doit être dans le `PATH`. Ensuite, `pab7` démarre Ollama tout seul si besoin.

## Lancer

| Commande | Effet |
|---|---|
| `pab7` | ouvre une conversation dans le dossier courant |
| `pab7 "question"` | ouvre une conversation avec ce premier message |
| `pab7 --continue` ou `-c` | reprend la dernière conversation de ce dossier |
| `pab7 --resume` ou `-r` | choisit une ancienne conversation de ce dossier |
| `pab7 -p "question"` | une seule réponse, sans modification ni commande |
| `cat f.txt \| pab7 -p "Résume"` | pareil, avec l'entrée standard |

## Dans la conversation

| | |
|---|---|
| `/help` | liste des commandes |
| `/clear`, `/compact`, `/context` | vider, résumer, mesurer la conversation |
| `/resume` | reprendre une ancienne conversation |
| `/model`, `/think` | changer de modèle, activer la réflexion |
| `/memory` | voir les notes |
| `/undo` | annuler la dernière modification de fichier faite par PAB7 dans cette session ; à répéter pour remonter |
| `/verify` | tests automatiques : `on`, `off`, ou la commande à utiliser pour ce dossier |
| `/init` | créer un `PAB7.md`, des consignes propres au dossier |
| `/exit` | quitter |
| `@fichier` | joindre un fichier ; on peut aussi glisser une image, un PDF, un CSV ou un Excel dans la fenêtre |
| `!commande` | lancer une commande toi-même ; sa sortie rejoint la conversation |
| Échap | interrompre |
| Maj+Tab | changer de mode : normal, modifications acceptées d'office, plan (ne change rien) |
| Ctrl+J | nouvelle ligne |

## Autorisations

| Action | Accord demandé |
|---|---|
| Lister, lire, chercher et calculer dans le dossier personnel | non |
| Lire hors du dossier personnel | oui |
| Créer ou modifier un fichier | oui, avec le diff ; l'ancienne version va dans `backups/` |
| Exécuter une commande | oui ; toujours, si elle est repérée comme risquée |
| Ajouter une note | non |

## Vérification automatique

Après une modification de code, PAB7 cherche les tests du projet (npm, pytest, unittest, cargo, go, make), demande l'accord pour les lancer, puis corrige en cas d'échec, 3 fois au maximum. Les fichiers Python, JSON et shell ont aussi un contrôle de syntaxe immédiat. Les tests tournent sans réseau, même local : ceux qui en ont besoin échoueront.

## Comptabilité et calculs

Demande simplement : « Quel est le total HT par client dans ventes.csv ? », « Quelles factures de factures.xlsx ne sont pas dans banque.csv ? ». On peut aussi glisser un fichier CSV ou Excel dans la fenêtre.

Le modèle choisit le calcul ; c'est [DuckDB](https://duckdb.org) qui le fait, au centime près. Les fichiers Excel sont lus par [Calamine](https://github.com/dimastbk/python-calamine). Les deux sont sous licence MIT et tournent en local. Les fichiers ne sont jamais modifiés.

- **Alertes ⚠** : montants illisibles (ignorés dans le calcul), doublons, unités mélangées, lignes « Total » qui seraient comptées deux fois. Lis-les toujours.
- **Résultat brut** : il s'affiche sous `Data(…)`. En cas de différence avec la phrase du modèle, c'est lui qui compte.
- **Alerte rouge** : un montant de la réponse ne vient d'aucun calcul ni fichier.

Le calcul est exact, mais le modèle peut choisir le **mauvais calcul** : mauvaise colonne, filtre oublié, TVA arrondie au total et non par facture. Ce n'est pas un logiciel de comptabilité certifié : fais valider les déclarations et le bilan. Dans un Excel, les formules sont lues avec leur dernière valeur enregistrée.

## Créer des fichiers

- **CSV et Excel** : « Mets le CA par client dans ca.xlsx ». Le résultat du calcul va directement dans le fichier, sans recopie par le modèle. Les CSV sont prévus pour un Excel français (points-virgules, virgules décimales).
- **PDF** : « Fais-en un rapport PDF avec une introduction et ce tableau ». Les tableaux viennent directement des calculs ; **le texte autour est écrit par le modèle et doit être relu** (il a par exemple écrit « un tiers » pour 38 %).

Un aperçu s'affiche avant chaque création, et `/undo` l'annule. Un fichier remplacé est d'abord copié dans `backups/`. Les factures ne sont pas prises en charge : ni numérotation, ni mentions légales, ni facturation électronique.

## Limites de la protection

- Les secrets sont reconnus à leur **nom ou emplacement** (`.env`, `.ssh`, `*.pem`, « password »…). Un mot de passe dans un fichier au nom banal n'est pas détecté.
- Les commandes de PAB7 tournent dans le bac à sable de macOS, sans ces fichiers ni réseau. Elles peuvent quand même modifier ou supprimer tes autres fichiers, sans sauvegarde : lis-les avant d'accepter.
- Les commandes que tu lances avec `!` ne passent pas par le bac à sable.
- La détection des commandes risquées est une aide, pas une garantie.

## Fichiers

| | |
|---|---|
| `main.py`, `agent.py`, `tools.py`, `data.py`, `export.py`, `verify.py` | interface, dialogue avec le modèle, outils et protections, calculs, création de fichiers, tests automatiques |
| `prompt.md` | les consignes de l'assistant |
| `config.json` | modèle et réglages |
| `memory/`, `backups/` | notes, conversations et sauvegardes ; jamais versionnés |

Voir aussi [la documentation du modèle local](docs/modele.md).

## Tests

```sh
.venv/bin/python -m unittest
```
