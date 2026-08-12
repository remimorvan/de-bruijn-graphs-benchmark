# Documentation de l'export RDF et requêtes correspondantes

## Prérequis

- Avoir le graphe vizitig (utilisé pour récuprérer les noms des couleurs, utiles dans les requêtes)
- Avoir produit la bdd sqlite avec script de Rémi (export_sqlite.py)

## Faire l'export

Utiliser le script `export_rdf.py`. 
Il y a trois fonctions d'export avec des formats RDF différents, précisés ci-dessous. 

Si gros fichier, commenter / décommenter les appels de ces fonctions dans `main()` pour n'exécuter que l'une ou l'autre.

## Formats RDF

Du plus simple au moins simple.
Format 1 est sous-graphe de Format 2, qui est sous-graphe de Format 3.

### Format 1

Fonction `export_format_1`.

En bref: Un seul type d'arête successeur, pas de degrée (la table `degrees` de la bdd relationnelle n'est pas utilisée).

Tout est comme on peut s'attendre. La seule chose à savoir que les informations pour les couleurs sont réifiées (pour pouvoir stoquer l'abondance de chaque couleur).

Extrait du graphe pour représenter la couleur `fuchsia` et son abondance pour le sommet `unitig`. 
```
ex:unitig  ex:colour     _:bn .
_:bn       ex:colour     ex:fuchsia .
_:bn       ex:abundance  x .
```

De même, l'orientation de brin (`leftsign`/`rightsign`, voir `queries/queries.md` "On directed paths") de chaque arête annotée est réifiée, puisque `ex:successor` seul ne peut pas porter d'information propre à l'arête. Encodage identique aux colonnes SQL `edges.leftsign`/`rightsign` (`1` pour `+`, `-1` pour `-`), en `xsd:byte`. Les arêtes d'un graphe construit sans `--edge-annotation` n'ont pas de réification.
```
_:be  ex:edgeSource  ex:u1 .
_:be  ex:edgeTarget  ex:u2 .
_:be  ex:leftsign    "1"^^xsd:byte .
_:be  ex:rightsign   "-1"^^xsd:byte .
```

### Format 2

Comme le Format 1, mais ajoute une arête `ex:total_degree` pour chaque sommet, et pour chaque couleur `couleur`, ajoute une arête `ex:dgeree` avec le degrée pour cette couleur seulement (extrait depuis la table `degrees`).

```
ex:unitig  ex:colour     _:bn .
_:bn       ex:colour     ex:fuchsia .
_:bn       ex:abundance  x .
_:bn       ex:degree     y .
```

### Format 3

Au Format 2 ajoute des arêtes de couleur.
Si les unitigs `u1` et `u2` ont tous deux la couleur `fuchsia` et sont voisins, alors on ajoute le triplet:
```
ex:u1  ex:fuchsia  ex:u2 .
```
Le prédicat `ex:fuchsia` est le même que celui qui représente la couleur dans le triplet `_:bn ex:colour ex:fuchsia`.

## Requêtes pour les différents formats

Les requêtes sont suffixées avec `_1`, `_2`, `_3`.

La requête de plus petit indice correspond au format nécessaire pour pouvoir exprimer cette requête.
Par exemple, bi-coloration peut être exprimée avec le format 1.
L'accessibilité colorée aura sans doute 3 comme plus petit indice.

Si on a plusieurs variantes pour la même requête, c'est qu'elle s'exprime de manières différentes pour le différents formats (il faut espérer que le format plus élevé sera plus efficace). Par exemple, tips aura une version `_1` et une version `_2`.

