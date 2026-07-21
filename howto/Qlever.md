# Installation et utilistion de Qlever

## Installation

https://docs.qlever.dev/quickstart/

## Prérequis

Installer Docker.

## Utilisation avec nos exemples

### Mise en place de la BDD qlever

0. Créer le graphe RDF (fichier .nt) avec le script `sqlite_to_rdf.py`. Par exemple, `cic_k31_f1_1.nt`
1. Créer un répertoire pour la bdd Qlever <br>
   Par ex. `cic_k31_f1_1.qlever` où le `_1` est pour le format 1 pour le RDF
2. Copier dans ce répertoire le fichier de configuration de `Qleverfile` (voir ci-dessous)
3. Copier le fichier `.nt` dans le répertoire.
4. `qlever index` 
5. `qlever start` <br>
   Pourrait nécessiter d'avoir Docker qui tourne. Le moyen le plus simple est d'ajouter l'utilisateur au groupe `docker` et de changer le groupe <br>
   ```
   sudo usermod -aG docker <user>  # Ajouter docker aux groupes de l'utilisateur 
   newgrp docker   # change le groupe courant à docker, ouvre un nouveau schell 
   ```
   Je suppose que c'est suffisant si on veut envoyer des requêtes. Pour l'instant j'utiliser l'UI dans le navigateur: `qlever ui`


Fichier `Qleverfile` de configuration Qlever, changer les deux endroits où le nom de la bdd apparait si nécessaire.
Note, je n'ai pas utilisé le `BASE_URL` pour l'instant.
```
# Fichier nommé Qleverfile dans le répertoire de la bdd
[data]
NAME              = cic_k31_f1_1
BASE_URL          = http://univ-lille.fr/dbg-benchmarking/
GET_DATA_CMD      = ""
DESCRIPTION       = De Bruijn graph of the CIC gene

[index]
INPUT_FILES     = cic_k31_f1_1.nt
CAT_INPUT_FILES = cat ${INPUT_FILES}
SETTINGS_JSON   = { "ascii-prefixes-only": false, "num-triples-per-batch": 100000 }

[server]
PORT               = 7022
ACCESS_TOKEN       = ${data:NAME}_7643543846jE3uAUwqJuFy
MEMORY_FOR_QUERIES = 5G
CACHE_MAX_SIZE     = 2G
TIMEOUT            = 30s

[runtime]
SYSTEM = native
IMAGE  = docker.io/adfreiburg/qlever:latest

[ui]
UI_CONFIG = default
```

### Changer les données
Pour la partie préparatoire, on peut changer les données de cette manière (par ex. après correction de bug dans l'export RDF). Je ne sais pas si ça réinitialise tout, donc pour la vraie expérimentation il faudrait faire la mise en place complète.

1. Copier le nouveau fichier .nt dans le répertoire de la BDD qlever
2. `qlever stop`
3. `qlever index --overwrite-existing`
4. `qlever start`

L'UI continue à tourner et quand on interroge on accède aux nouvelles données.

## Trucs et astuces

Des problèmes que j'ai rencontrés, et comment les résoudre:

### Tuer un processus Qlever ou Docker

Je n'y connais rien à Docker, mais j'ai remarqué que quand je tue un processus qlever, il revient de suite. Je suppose que docker le relance.

Il m'est arrivé aussi que j'ai déjà une instance de qlever qui tourne et occupe le port pour l'UI, donc je ne peux pas réutiliser pour l'autre. Voici quelques commandes utiles.

**Tuer un processus dans docker:**
```
docker ps   # liste des processus
docker stop <CONTAINER ID>
```

**Arrêter docker:**
```
sudo systemctl stop docker.service 
sudo systemctl stop docker.socket      
```
Ensuite le démon docker ne marche plus. 
Je ne sais plus s'il faut faire `sudo systemctl start docker.service`, ou bien en ayant le groupe courant `docker` il suffit d'exécuter les commandes qlever et docker est lancé.


