# Configuration et validité des benchmarks de graphes

Constats des expériences des 23 au 27 octobre 2026 sur LadybugDB, Neo4j,
DuckDB et Virtuoso. Les réglages de mémoire, de parallélisme et de cache
modifient les résultats. Certains échecs relèvent cependant de l’import,
d’une requête différente ou d’un export incorrect ; ils doivent rester
séparés des performances de requêtes valides.

Les observations ci-dessous sont historiques, sur les versions et scripts
testés. Elles ne constituent ni un classement général des moteurs ni une
preuve de significativité statistique. Les requêtes et les résultats
existants ne sont pas modifiés par ce rapport.

## Périmètre des mesures

| Série | Machine et limites | Travail chronométré |
| --- | --- | --- |
| `query_topo` local | Environ 30 Gio de RAM, six cœurs physiques ; pools Ladybug de 2 Gio ; cgroups propres aux séries, sans swap | Connexion persistante, requête et consommation du scalaire ; import, préparation et échauffement exclus |
| Audits distants des graphes publics | Environ 62,62 Gio déclarés par le système, 64 CPU logiques ; cgroup de 48 Gio sans swap, sans quota CPU ni restriction d’affinité | Pour les requêtes du benchmark : initialisation du CLI, ouverture de la base, exécution et sortie ; démarrage des serveurs exclus |
| Balayage sparse local du 27 octobre | Même machine locale ; cgroup de 18 Gio, pool de 2 Gio, affinité sur six cœurs physiques | Un échauffement puis trois répétitions ; seuil et nombre de threads réglés hors mesure ; une même base importée partagée par tous les seuils |

Les audits distants ne valident pas la configuration à 96 Go évoquée au
début de la session. Les scripts principaux audités étaient au commit
`5e3ab41196bcc0b7feb81667d141a09c55e44d30`, puis au commit
`1db62417aeeecc4c6cec1b189d54e77463c1fc8e` pour Virtuoso. Le rapport est
ajouté sur la base de `code` au commit
`571391eeaad4ef6d61a6205782b8e703a880977e`. Les expériences synthétiques
isolées sont conservées avec leur code et leurs empreintes.

## Défauts de budget mémoire et de spilling

### Le budget interne ne remplace pas le cgroup

Ladybug 0.21.0 dimensionne automatiquement son buffer pool à 80 % de la
mémoire physique obtenue par `sysconf`. Cette voie ne lit pas la limite du
cgroup. Les allocations hors pool et le cache de fichiers s’ajoutent au
budget géré. Un pool de 32 Gio dans un cgroup de 48 Gio n’empêche donc pas
un OOM du processus.

Les helpers Neo4j et Virtuoso utilisent `MemAvailable` de l’hôte via
[`available_memory_mb`](../../utils/neo4j_server.py), également sans
appliquer la limite du cgroup. Pour Neo4j 5.26.31, la configuration réellement
générée lors de l’essai était `heap=23400m`, `pagecache=27000m` : leur somme
est de 49,219 Gio, avant les autres allocations, pour un cgroup de 48 Gio.
Neo4j a refusé de démarrer. Les quatre lignes `ERROR` de cette configuration
ne sont pas des temps de requêtes : aucune requête n’a été exécutée.

Le dimensionnement explicite pour 48 Gio, soit 18 Gio de heap et 20 Gio de
page cache, démarre. Avec GDS, passer de 4 Gio/4 Gio à 18 Gio/20 Gio ne donne
pas de gain net établi sur les trois répétitions disponibles. Plus de
mémoire ne suffit pas à expliquer les lenteurs observées.

Pour Virtuoso 7.2.17, le helper réserve la moitié du budget calculé aux
buffers de 8 Kio et un quart à `MaxQueryMem`. Le calcul hors cgroup est le
même risque de surdimensionnement. Aucun OOM du cgroup n’a été observé
dans les essais Virtuoso ; il ne faut pas lui attribuer ses erreurs de
mémoire transitive.

**Conséquence expérimentale :** fixer séparément le plafond global et les
budgets internes, garder une marge pour les autres allocations et
journaliser les paramètres du processus qui exécute réellement les requêtes.
Le processus DuckDB testé dans le cgroup déclarait effectivement
**38,3 Gio**. Une sonde séparée, lancée hors cgroup, ne remplace pas cette
valeur effective.

Sources : [observations et réglages effectifs](report_config_data/observations.json),
[audit Neo4j](report_config_data/neo4j-comparison.json),
[source Ladybug du dimensionnement](report_config_data/ladybug_source/database.cpp),
[constante 0,8](report_config_data/ladybug_source/constants.h).

### Les OOM Ladybug reproduits appartiennent à l’import des couleurs

Le graphe public `covid_032768g_k31_f1` possède 69 929 unitigs, mais
818 568 261 associations de couleur. Les autres annotations représentent
89 487 associations et 56 noms. Le nombre d’unitigs seul décrit donc mal
le volume chargé.

| Pool Ladybug | Étape d’échec | Résultat observé |
| --- | --- | --- |
| Automatique | `COPY HasColour` | Processus tué par l’OOM du cgroup de 48 Gio |
| 32 Gio explicites | `COPY HasColour` | Même OOM du cgroup |
| 16 Gio explicites | `COPY HasColour` | Exception interne « buffer pool is full » après 1 970,544 s de cette instruction |

Le spilling était déclaré actif pendant ces imports. Il n’a pas suffi à
les terminer. Les requêtes n’ont pas été lancées sur cet export inachevé.
À 128 couleurs, l’import complet réussit et les requêtes testées terminent
sans OOM, avec des parcours parfois très lents. La session reproduit donc
un problème d’import à grand volume ; elle n’isole pas la cause de tous les
OOM de requêtes signalés dans les autres projets.

Le `parallel=false` relevé dans
[`csv_to_pg.cypher`](../../export_dbs/templates/csv_to_pg.cypher) concerne
`COPY Annotations`, la table des noms d’annotations. Il ne s’applique ni à
`COPY HasAnnotation` ni à `COPY HasColour`. Aucun essai ne démontre qu’il
explique les lenteurs ou les OOM observés.

Sources : [journaux et étapes extraits](report_config_data/observations.json),
[import automatique](report_config_data/baseline-evidence.tar.gz),
[pool 32 Gio](report_config_data/pool32-evidence.tar.gz),
[pool 16 Gio](report_config_data/pool16-evidence.tar.gz).

### Lecture seule et base mémoire désactivent le spiller Ladybug

Le CLI du benchmark est lancé avec `-r`. Dans Ladybug 0.21.0, le constructeur
du buffer manager crée le spiller uniquement pour une base persistante
ouverte en écriture. `CALL spill_to_disk=true` est refusé pour une base en
mémoire ou en lecture seule. Le booléen retourné par `current_setting` ne
suffit donc pas à démontrer qu’un spiller existe et fonctionne.

C’est une restriction confirmée dans les sources, pas une reproduction
d’un OOM de requête corrigé en retirant `-r`. Une comparaison autorisant le
spill mesurerait un autre protocole d’E/S que les parcours strictement RAM.

Sources : [création du spiller](report_config_data/ladybug_source/buffer_manager.cpp),
[validation du réglage](report_config_data/ladybug_source/settings.cpp),
[commande du CLI](../../utils/engines.py). Les empreintes Git des sources
0.21.0 sont vérifiées dans [observations.json](report_config_data/observations.json).

### Deux et huit Gio ne définissent pas le même classement DuckDB

Dans `query_topo`, six configurations DuckDB 2.0.0 échouent à 2 Gio de mémoire
gérée : chaîne, arbre et grille symétriques, avec cycle déconnecté et ids
aléatoires, à un et six threads. Les six reprises à 8 Gio réussissent, avec
cinq répétitions chacune, sans spill. Les échecs à 2 Gio restent conservés.

Cette reprise démontre un effet du budget mémoire. Elle ne permet pas de
classer ces résultats à 8 Gio avec les autres moteurs restés à 2 Gio comme
si les budgets étaient égaux. Les pools restent, dans tous les cas, des
limites internes différentes d’un plafond global de RSS.

Sources : [configurations à 2 Gio](report_config_data/traversal-duckdb2-20261025/comparison.csv),
[reprises à 8 Gio](report_config_data/traversal-duckdb2-20261025-8g/comparison.csv).

## Parallélisme et seuil sparse

### Un nombre maximal de threads peut ralentir DuckDB

Sur le graphe réel à 2 048 couleurs, DuckDB 2.0.0 a été testé avec
1, 2, 3, 4, 8, 16, 32 et 64 threads. Les requêtes et le fichier natif sont
identiques. Médianes en secondes :

| Threads | gp02 en s | gp11 en s | Répétitions par requête |
| --- | --- | --- | --- |
| 1 | 0,406 | 1,699 | 10 |
| 2 | 0,551 | 3,177 | 5 |
| 3 | 0,703 | 4,014 | 5 |
| 4 | 0,703 | 3,790 | 5 |
| 8 | 0,818 | 4,661 | 5 |
| 16 | 0,968 | 6,348 | 5 |
| 32 | 1,085 | 6,528 | 5 |
| 64 | 1,135 | 7,374 | 5 |

Il n’y a pas de meilleur réglage intermédiaire observé pour ces deux
parcours : un thread est le plus rapide parmi les valeurs testées.
Cela ne signifie pas que toutes les classes préfèrent un thread.
Le premier réglage possède dix répétitions, les autres cinq ; les
180 sorties du balayage, toutes classes confondues, concordent par empreinte.
Les temps comprennent le CLI et l’ouverture de la base.

Les contrôles `ANALYZE` et `preserve_insertion_order=false` sur les requêtes
DuckDB 1.5.5 du graphe à 128 couleurs ne montrent pas de gain majeur dans
les trois répétitions disponibles. Ils ne sont pas établis comme les causes
principales des lenteurs de cette série.

Sources : [balayage DuckDB](report_config_data/thread-sweep-comparison.json),
[contrôles DuckDB 1.5.5](report_config_data/comparison.json).

### Le réglage sparse Ladybug dépend de la requête et de la topologie

Sur le petit graphe réel à 128 couleurs, le même CLI Ladybug 0.21.0 à
64 threads, en lecture seule, produit les temps suivants :

| Cible | Seuil 1000 en s | Seuil 10⁹ en s | Répétitions par case |
| --- | --- | --- | --- |
| gp02 | 276,857 | 108,260 | 1 |
| gp11 | 423,975 | 160,112 | 1 |

Le passage de `1000` à `10⁹` conserve les empreintes attendues. Mais il n’y
a qu’une exécution complète par case : c’est un effet descriptif sur cet
essai, pas une estimation stable ni un test de significativité.
Le contrôle API à un thread change aussi le client ; il n’isole pas à lui
seul l’effet du nombre de threads. Le contrôle API à huit threads a été
interrompu, celui à 64 threads n’a pas été exécuté.

Sur les graphes synthétiques `query_topo`, l’effet est inverse. Avec
2 104 831 sommets, ingestion ordonnée, arcs orientés, sans composant
déconnecté, six threads et un pool de 2 Gio, les médianes sont :

| Seuil | Chaîne en s | Arbre en s | Grille en s |
| --- | --- | --- | --- |
| 0 | 20,146 | 0,569 | 0,767 |
| 1000 | 20,581 | 0,619 | 0,785 |
| 10000 | 20,442 | 0,579 | 0,771 |
| 10⁹ | TIMEOUT 60 s | 1,890 | 12,218 |

Le balayage complet comprend aussi 73 711 sommets et le seuil 64 :
54 configurations, 147 mesures réussies après échauffement et cinq timeouts
d’échauffement. Chaque succès a le résultat et l’empreinte attendus ; aucun
OOM ni intervalle mesuré exclu pour lecture physique ou défaut majeur.

Le seuil porte, pour `SPFrontierPair`, sur les entrées mémorisées, avec la
condition `sparseFrontier->size() > threshold`. Le chemin sparse exécute
`runSparse()` directement ; le chemin dense distribue le travail. La
recherche de la frontière active sparse parcourt les entrées mémorisées et
filtre leur numéro d’itération. Cela explique la perte de parallélisme et
fournit un mécanisme de coût répété sur les chaînes profondes. Aucun compteur
de transition ni profilage CPU par fonction n’a été collecté : les parts
exactes de chaque opération ne sont pas mesurées.

Sources : [contrôles sur graphe réel](report_config_data/configuration-comparison.json),
[balayage synthétique](report_config_data/topology_sparsity/summary.json),
[mesures brutes](report_config_data/topology_sparsity/raw.csv).

![Effet du seuil sparse à un et six threads](report_config_data/topology_sparsity/thresholds.png)

### Les paramètres GDS ne rendent pas Dijkstra parallèle

Les essais Neo4j utilisent GDS 2.13.13. L’implémentation Dijkstra est
séquentielle ; augmenter `concurrency` ne suffit pas à accélérer ce calcul.
La projection et les autres opérations ont leur propre coût et leurs
propres possibilités de parallélisme. Le runtime Cypher `SLOTTED` observé
ne doit pas non plus être confondu avec un essai du runtime parallèle.

Le nombre de threads configuré n’est donc pas une mesure du parallélisme
réel de toute la requête. Les rapports CPU/temps aident à l’observer, mais
incluent aussi l’agrégation, le client et les tâches annexes.

Sources : [profils de l’audit](report_config_data/neo4j-comparison.json),
[documentation Dijkstra](https://neo4j.com/docs/graph-data-science/current/algorithms/dijkstra-source-target/).

## Cache et périmètre chronométré

### La purge des plans Neo4j change le régime mesuré

Le benchmark appelle `CALL db.clearQueryCaches()` avant chaque répétition,
alors que les autres moteurs n’ont pas nécessairement une purge équivalente.
Il mesure ainsi un régime de recompilation répétée pour Neo4j.

Un diagnostic séparé conserve la connexion Bolt, effectue quatre
échauffements puis cinq répétitions de chaque mode dans un ordre mélangé.
La projection GDS est reconstruite dans les deux modes. Médianes en secondes :

| Cible | Plans purgés en s | Plans conservés en s | Répétitions |
| --- | --- | --- | --- |
| gp02 | 0,755 | 0,510 | 5 par mode |
| gp11 | 0,496 | 0,296 | 5 par mode |

Ce diagnostic ne comprend pas le démarrage du client ; ses valeurs ne sont
pas directement comparables aux temps CLI du benchmark. Supprimer la purge
changerait le protocole : il faut publier distinctement le régime avec
recompilation et le régime avec plans conservés. Le réglage n’a pas été
supprimé dans la branche du rapport.

Source : [mesures de cache](report_config_data/neo4j-plan-cache-comparison.csv),
[preuves et scripts](report_config_data/neo4j-evidence.tar.gz).

### Temps CLI et temps de calcul ne sont pas interchangeables

Les sondes `SELECT 1` du 26 octobre donnent environ 0,051 s pour DuckDB 1.5.5
et 0,155 s pour DuckDB 2.0.0, sur dix lancements chacune. Elles incluent
l’initialisation du CLI et le mécanisme d’attente du lanceur. Elles ne
mesurent pas le seul opérateur SQL et ne doivent pas être soustraites
comme une constante universelle. Le commit `1db6241` introduit aussi
`-no-agent` pour le CLI 2.0 ; ces sondes antérieures ne quantifient pas
l’effet de ce nouveau drapeau.

`query_topo` conserve au contraire les connexions et exclut l’import et le
démarrage. Dans les audits distants, l’éviction est demandée par classe ;
les répétitions suivantes peuvent réutiliser le cache de pages du système.
Un processus CLI neuf n’implique pas un cache de fichiers froid. Les profils
instrumentés sont des diagnostics séparés des répétitions ordinaires.

Les premières mesures CPU Neo4j omettaient le serveur enfant créé depuis
un thread du lanceur. La série locale validée corrige la découverte des
descendants. Les premières explorations, dont un résultat Ladybug tronqué
à grande profondeur, restent des échecs et ne sont pas agrégées avec cette
série validée.

Sources : [sondes CLI](report_config_data/startup-comparison.json),
[protocole distant](report_config_data/versions-comparison.json),
[corrections de la série locale](report_config_data/historical_notes/traversal_ram_report.txt).

## Limites internes et validité des résultats Virtuoso

Virtuoso 7.2.17 impose par défaut **1 000 000 000 octets** de mémoire
transitive. Ce plafond est distinct de `MaxQueryMem`. Les parcours courts
et longs échouent à cette limite sur les graphes à 128 et 2 048 couleurs.
Aucun de ces échecs n’est un OOM du cgroup.

La limite peut être relevée, contrairement à la note historique du dépôt :

```ini
[Flags]
tn_max_memory = 4294967296
```

Le binaire confirme cette valeur par `sys_stat`. Sur le graphe à 128
couleurs, le contrôle conserve 4 Gio de buffers, 2 Gio de `MaxQueryMem` et
64 threads. Les deux parcours échouent encore au nouveau plafond après
80,801 s et 61,419 s. Augmenter le
budget repousse l’erreur ; cela ne valide pas la requête.

Deux défauts de requête et de données empêchent une comparaison globale :

- Le parcours SPARQL renvoie des couples d’extrémités et un nombre d’arêtes,
  alors que la spécification commune demande une longueur minimale en
  nucléotides. Le normaliseur du benchmark renvoie encore `not supported`
  pour ces lignes. La classe reste exclue d’un classement de temps valides.
- L’export RDF des couleurs utilise une IRI comme objet du lien depuis
  l’unitig et un nœud anonyme distinct pour l’abondance. Sur le graphe à
  128 couleurs, la jointure retrouve zéro association complète pour
  240 607 associations SQLite. Les trois classes effectivement testées ne
  lisent pas les couleurs ; les résultats `tips` et `simple_bubbles`
  concordent avec DuckDB. Ce défaut ne suffit pas à invalider ces deux classes.

Sources : [audit Virtuoso et contrôle RDF](report_config_data/virtuoso-comparison.json),
[requêtes et sorties brutes](report_config_data/virtuoso-detail-evidence.tar.gz).

## Portée statistique et actions sur le protocole

Les répétitions sur une base déjà importée décrivent la variabilité de
l’exécution sur ce store. Elles ne sont pas des réplications indépendantes
de la génération du graphe, de l’import ou de la machine. Une seule graine
et une seule machine par série ne permettent pas de généraliser une
optimum de threads ou un effet de topologie.
Aucun test de significativité ni intervalle de confiance entre moteurs
n’a été calculé dans ces diagnostics.

Les effets très grands, les sorties incorrectes et les refus de démarrer
sont établis sur les cas observés. Les petits écarts entre seuils ou entre
budgets mémoire restent descriptifs. Les comparaisons de versions DuckDB
reposent sur le même fichier natif 1.5.5 ; elles mesurent sa lecture et les
requêtes testées, pas une comparaison d’ingestions natives de chaque version.

Pour rendre les prochains résultats interprétables :

1. Enregistrer la phase et la cause d’échec : import, démarrage, compilation,
   requête, limite interne, OOM du noyau, timeout ou interruption opérateur.
   Une configuration non exécutée et une configuration échouée sont distinctes.
2. Dimensionner les budgets dans la limite effective du cgroup, conserver
   les compteurs `memory.events` et les réglages de chaque worker. Une sonde
   extérieure ne remplace pas ces valeurs.
3. Publier le nombre de threads et le seuil sparse avec chaque résultat ;
   comparer le défaut à un balayage explicite, pour chaque classe de requête.
4. Séparer démarrage, recompilation, régime chaud et régime avec éviction.
   Ne pas mélanger clients persistants, CLI neufs et temps natifs.
5. Vérifier les résultats avant d’interpréter les temps. Un premier essai
   Ladybug avec fichier d’initialisation ajoutait une ligne de diagnostic
   dans stdout et faussait les hashes ; seule la reprise vérifiée est utilisée
   pour la comparaison sparse. Un hash identique ne prouve pas l’équivalence
   de requêtes dont la normalisation est incomplète.
6. Garder les échecs et les mesures brutes. Un timeout à 60 s n’est pas une
   médiane de 60 s. Les reprises à 8 Gio ne remplacent pas les échecs à 2 Gio.
7. Pour établir un petit effet de performance, répéter les imports et les
   graines, mélanger les configurations, rapporter les distributions et
   construire l’analyse statistique au niveau des répétitions réellement
   indépendantes.

Les changements d’algorithme, tels que l’énumération des chemins Neo4j
`_all` versus Dijkstra GDS, doivent rester des variantes explicites. Les
deux requêtes `_all` du graphe à 2 048 couleurs dépassent 60 s, alors que les
variantes GDS terminent. Cela ne démontre pas un défaut de cache ou de RAM.
Toute correction des sémantiques de requêtes nécessite une revue séparée.

## Traçabilité

Les fichiers de [report_config_data](report_config_data/) conservent les
synthèses structurées, les mesures brutes et les archives d’origine utiles
à ces constats. [observations.json](report_config_data/observations.json)
relie les réglages et les étapes d’échec aux traces originales.
[SHA256SUMS](report_config_data/SHA256SUMS) donne les empreintes des fichiers
joints. Les chemins temporaires présents dans les journaux sont ceux des
machines d’exécution ; les données publiques du graphe peuvent être
retrouvées dans le [dépôt Zenodo](https://zenodo.org/records/23661784).
