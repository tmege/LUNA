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
| `pab7 -p "question"` | une seule réponse ; modifications et commandes refusées, sauf avec `--mode` |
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
| Maj+Tab ou `/mode` | changer de mode (voir plus bas) |
| `/add-dir dossier` | l'autoriser à travailler aussi dans un autre dossier |
| Ctrl+J | nouvelle ligne |

## Voix

Installation, une seule fois (environ 750 Mo à télécharger) :

```sh
uv pip install --python .venv/bin/python -r requirements-voice.txt
pab7 --setup-voice
```

Ensuite, `/voice` dans une conversation, ou `pab7 --voice` :

- « **Pabby**, quelle heure est-il ? » d'une traite, ou « Pabby », un signal sonore, puis ta demande.
- Après une réponse, tu as 7 secondes pour enchaîner sans redire son nom.
- « **Pabby, stop** » l'interrompt. « Pabby, bonne nuit » ou Échap quitte le mode vocal et ferme le micro.

La première fois, macOS demande l'accès au micro pour ton terminal.

**Confidentialité.** Quand le mode vocal est actif, tout ce qui se dit près du micro est transcrit sur ton Mac, pour y chercher « Pabby ». Le reste est oublié aussitôt : ni son, ni texte enregistré. Les demandes adressées à PAB7 sont gardées avec la conversation, comme un message tapé.

**Sécurité.** PAB7 ne reconnaît pas qui parle. Le mode vocal repasse donc en `manual`, et les autorisations se donnent au clavier. Il peut toutefois lire à voix haute les fichiers du dossier de travail.

**Limites.** « Pabby » n'est pas un vrai mot : il est reconnu par ses transcriptions voisines (Baby, Paby, Fabi…, liste `VARIANTS` dans `voice.py`). Une phrase qui commence par « Baby » le réveille donc aussi. Avec les haut-parleurs du Mac, l'interrompre pendant qu'il parle est moins fiable qu'avec un casque.

Dans `config.json` : `wake_word` change le mot, `voice` change la voix (`fr_FR-tom-medium`, `fr_FR-upmc-medium`, `fr_FR-siwis-medium`…, à télécharger avec `pab7 --setup-voice`).

Briques : [onnx-asr](https://github.com/istupakov/onnx-asr) avec Parakeet v3 (écoute), Silero (détection de parole), [Piper](https://github.com/OHF-Voice/piper1-gpl) (voix).

## Dossier de travail

PAB7 travaille dans le dossier où il est lancé. Ailleurs, il demande : une fois, ou pour toute la session. Pour lui ouvrir un autre dossier en lecture et en écriture : `/add-dir ~/Documents/Compta`, ou `pab7 --add-dir ~/Documents/Compta`. Un fichier que tu joins avec `@` ou que tu glisses est lu sans question.

Lance-le dans un dossier précis : depuis ton dossier personnel, il aurait accès à tout.

## Modes

| Mode | Modifier un fichier | Lancer une commande |
|---|---|---|
| `manual` (au départ) | demande | demande |
| `accept edits` | fait | demande |
| `plan` | interdit | interdit |
| `auto` | fait | fait, sauf si elle est repérée comme risquée |

Dans tous les modes, il demande avant de sortir du dossier, et les secrets restent bloqués. Pour démarrer dans un mode : `pab7 --mode auto`. Avec `pab7 -p`, ce qui demanderait un accord est refusé.

**En mode `auto`**, une commande non repérée comme risquée, par exemple un script, peut modifier ou supprimer des fichiers du dossier, sans sauvegarde ni `/undo`. Utilise-le dans un projet suivi par Git ou sur une copie, pas sur ta comptabilité d'origine.

## Vérification automatique

Après une modification de code, PAB7 cherche les tests du projet (npm, pytest, unittest, cargo, go, make), demande l'accord pour les lancer, puis corrige en cas d'échec, 3 fois au maximum. Les fichiers Python, JSON et shell ont aussi un contrôle de syntaxe immédiat. Les tests tournent sans réseau, même local : ceux qui en ont besoin échoueront.

## Comptabilité et calculs

Demande simplement : « Quel est le total HT par client dans ventes.csv ? », « Quelles factures de factures.xlsx ne sont pas dans banque.csv ? ». On peut aussi glisser un fichier CSV ou Excel dans la fenêtre.

Le modèle choisit le calcul ; c'est [DuckDB](https://duckdb.org) qui le fait, au centime près. Les fichiers Excel sont lus par [Calamine](https://github.com/dimastbk/python-calamine). Les deux sont sous licence MIT et tournent en local. Les fichiers ne sont jamais modifiés.

- **Alertes ⚠** : montants illisibles (ignorés dans le calcul), doublons, unités mélangées, lignes « Total » qui seraient comptées deux fois. Lis-les toujours.
- **Résultat brut** : il s'affiche sous `Data(…)`. En cas de différence avec la phrase du modèle, c'est lui qui compte.
- **Chiffres sans source** : en test, le modèle a parfois calculé un montant de tête, et faux. PAB7 le détecte et lui fait refaire le calcul, une fois. S'il en reste, ils sont signalés en rouge : ne les utilise pas. En mode vocal, rien n'est lu avant ce contrôle.

Le calcul est exact, mais le modèle peut choisir le **mauvais calcul** : mauvaise colonne, filtre oublié, jours comptés à la place des ventes (vu en test), TVA arrondie au total et non par facture. Ce n'est pas un logiciel de comptabilité certifié : fais valider les déclarations et le bilan. Dans un Excel, les formules sont lues avec leur dernière valeur enregistrée.

## Créer des fichiers

- **CSV et Excel** : « Mets le CA par client dans ca.xlsx ». Le résultat du calcul va directement dans le fichier, sans recopie par le modèle. Les CSV sont prévus pour un Excel français (points-virgules, virgules décimales).
- **PDF** : « Fais-en un rapport PDF avec une introduction et ce tableau ». Les tableaux viennent directement des calculs ; **le texte autour est écrit par le modèle et doit être relu** (il a par exemple écrit « un tiers » pour 38 %).

Un aperçu s'affiche avant chaque création, et `/undo` l'annule. Un fichier remplacé est d'abord copié dans `backups/`. Les factures ne sont pas prises en charge : ni numérotation, ni mentions légales, ni facturation électronique.

## Limites de la protection

- Les secrets sont reconnus à leur **nom ou emplacement** (`.env`, `.ssh`, `*.pem`, « password »…). Un mot de passe dans un fichier au nom banal n'est pas détecté.
- Les commandes de PAB7 tournent dans le bac à sable de macOS : pas de réseau, pas de secrets, pas de lecture dans le reste du dossier personnel (sauf les programmes installés), et écriture limitée au dossier de travail et aux fichiers temporaires. Dans ce dossier, elles peuvent modifier ou supprimer sans sauvegarde.
- Les commandes que tu lances avec `!` ne passent pas par le bac à sable.
- La détection des commandes risquées est une aide, pas une garantie.

## Fichiers

| | |
|---|---|
| `main.py`, `agent.py`, `tools.py`, `data.py`, `export.py`, `verify.py`, `voice.py` | interface, dialogue avec le modèle, outils et protections, calculs, création de fichiers, tests automatiques, voix |
| `prompt.md` | les consignes de l'assistant |
| `config.json` | modèle et réglages |
| `memory/`, `backups/` | notes, conversations et sauvegardes ; jamais versionnés |

Voir aussi [la documentation du modèle local](docs/modele.md).

## Tests

```sh
.venv/bin/python -m unittest
```
