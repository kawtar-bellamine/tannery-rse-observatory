# Observatoire RSE des tanneries

**Mesurer, comparer et réduire l'empreinte environnementale (énergie, eau, déchets, carbone) d'un panel de tanneries fournisseurs, en s'appuyant sur les meilleures techniques disponibles européennes, pour préparer les groupes techniques d'un observatoire et piloter les feuilles de route RSE.**

**[Tableau de bord en ligne](https://kawtar-bellamine.github.io/tannery-rse-observatory/)** · [Note de préparation de la journée Observatoire (PDF)](docs/note_journee_observatoire.pdf)

![Tableau de bord](docs/apercu.png)

## Ce que fait l'outil

1. **Fiabilise les relevés mensuels** des fournisseurs : code fournisseur inconnu, fournisseur qui n'envoie rien, mois mal saisi, doublons, deux relevés différents pour le même mois, valeurs manquantes, illisibles ou négatives (les décimales à la française comme « 1 200,5 » sont acceptées), tonnage nul, volume d'eau saisi en litres, gaz saisi en MWh, déchets valorisés supérieurs aux déchets produits, mois manquants. Chaque anomalie est écartée des calculs et signalée au fournisseur, jamais corrigée en silence.
2. **Calcule les indicateurs** par tonne de peau brute : eau (m³/t), énergie (GJ/t), carbone des scopes 1 et 2 (kgCO₂e/t) et taux de valorisation des déchets.
3. **Compare chaque tannerie aux meilleures techniques disponibles** (MTD) : la fourchette d'eau selon le procédé (wet blue ou cuir fini) et selon que les peaux sont salées, et le plafond d'énergie.
4. **Note chaque fournisseur dans une scorecard** sur 5 piliers de 20 points, avec des règles publiables : eau, énergie, déchets, respect de la feuille de route, qualité des données.
5. **Prépare la journée Observatoire** : un groupe technique par thème (énergie, eau, déchets), une tannerie référente, les participants et les sujets de travail communs, les points à régler avant la journée et un déroulé proposé, réunis dans une note d'une page.
6. **Chiffre le potentiel de réduction** si chaque tannerie rejoignait la référence MTD, et **suit les feuilles de route** : statut de chaque action (réalisée à l'échéance, en retard, échue non réalisée, à venir) et effet mesuré dans les données.
7. **Livre un modèle Power BI** en étoile (table de faits, dimensions, mesures DAX) et une scorecard Excel (mise en forme conditionnelle, feuilles de route, qualité des données, règles de notation).
8. **Tableau de bord web** : scorecard triable, écarts aux MTD, potentiel par tannerie, tendance mensuelle, feuilles de route, groupes techniques et qualité des données, en thème clair ou sombre.

## Résultats sur le panel (10 tanneries fictives, novembre 2025 à octobre 2026)

| Indicateur | Résultat |
|---|---|
| Relevés contrôlés | 220, dont 6 anomalies écartées et signalées (toutes les erreurs injectées, aucune fausse alerte) |
| Carbone des scopes 1 et 2 | 9 399 tCO₂e sur 12 mois |
| Tanneries au-delà des MTD | 5 sur l'eau, 5 sur l'énergie ; 5 sous 80 % de valorisation des déchets |
| Potentiel si chacune rejoint la référence | 34 534 m³ d'eau, 17 560 GJ et 782 tCO₂e par an |
| Effet des feuilles de route | Tannerie Normande : −16 % d'eau par tonne après les compteurs par atelier et les lavages par lots |

![Note de préparation](docs/apercu_note.png)

## Références (toutes sourcées)

| Donnée | Valeur | Source |
|---|---|---|
| Eau, peaux bovines jusqu'au cuir fini | 16 à 25 m³/t (fraîches), 19 à 28 m³/t (salées) | Décision 2013/84/UE, conclusions MTD tannage, MTD 4, tableau 1 |
| Eau, jusqu'au wet blue | 10 à 15 m³/t (fraîches), 13 à 18 m³/t (salées) | Même tableau |
| Énergie | moins de 14 GJ/t (cuir fini), moins de 3 GJ/t (wet blue) | MTD 27, tableau 6 |
| Déchets | valorisation des sous-produits, refendage en tripe, récupération du chrome | MTD 21 à 25 (sans valeur chiffrée) |
| Gaz naturel | 0,215 kgCO₂e/kWh PCS, mix 2022 | Nos Gestes Climat, intensité carbone du gaz |
| Électricité France | 30,2 gCO₂e/kWh en cycle de vie, 2024 | RTE, Bilan électrique 2024, chapitre Les émissions |

## Fiabilité

- **43 tests**, dont un audit indépendant. Il recalcule tout en Python pur à partir des fichiers bruts, sans réutiliser le code d'analyse :
  - les anomalies, qui doivent correspondre exactement aux erreurs injectées ;
  - chaque indicateur et le carbone total ;
  - le potentiel d'économie d'eau ;
  - chaque note de la scorecard, à partir de ses règles publiées ;
  - les groupes techniques et leur tannerie référente ;
  - la cohérence entre le modèle Power BI, le classeur Excel et la note PDF.
- **L'audit tourne sur 3 jeux de données** en intégration continue, et il est passé sur 40 autres générés au hasard. Des erreurs introduites volontairement dans le code (facteur gaz, fourchette MTD, seuil de détection, cible de valorisation, règle de notation) le font bien échouer.
- **Cas limites testés et corrigés**, chacun couvert par un test :
  - un second relevé différent pour le même mois, une valeur manquante, illisible ou négative, un mois mal saisi ;
  - un code fournisseur absent du référentiel (la chaîne plantait), un fournisseur du référentiel qui n'envoie aucun relevé (il était ignoré sans alerte) ;
  - plusieurs fichiers fournisseurs concaténés (la validation plantait) ;
  - une tannerie tout électrique (son gaz nul déclenchait une fausse alerte d'unité) ;
  - un nouveau fournisseur sans historique : l'évolution est affichée « n.d. » au lieu de produire un fichier de données illisible pour le tableau de bord ;
  - une note PDF avec beaucoup d'anomalies : le texte continue sur une page suivante au lieu d'être coupé.
- **Intégration continue** GitHub Actions (ruff, pytest, chaîne complète).

## Lancer le projet

```bash
pip install -r requirements.txt
python -m observatoire.generate   # jeu de données fictif et reproductible
python -m observatoire.pipeline   # validation, indicateurs, scorecard, groupes, Power BI, Excel, note PDF
python -m pytest -q
python -m http.server -d docs     # tableau de bord sur http://localhost:8000
```

Pour Power BI : importer les fichiers de `data/out/powerbi/` (`fait_releves`, `dim_tannerie`, `dim_mois`, `fait_actions`), relier les tables par `tannerie` et `mois`, marquer `dim_mois` comme table de dates (colonne `mois` au format date), puis coller les mesures de `mesures.dax`.

## Limites

- Les données sont **fictives** : aucune tannerie réelle, mais des ordres de grandeur cohérents avec les MTD.
- Le périmètre carbone couvre les **scopes 1 et 2** des tanneries (gaz et électricité). L'empreinte des peaux, des produits chimiques et du transport (scope 3) demanderait des données fournisseurs supplémentaires.
- Les facteurs d'émission sont ceux de la France. Un fournisseur hors de France demanderait le facteur électrique de son pays.

## Structure

```
observatoire/
  referentiels.py   valeurs MTD et facteurs d'émission, avec leurs sources
  generate.py       jeu de données fictif, feuilles de route et vérité des erreurs injectées
  analyse.py        validation, indicateurs, scorecard, groupes techniques, potentiel
  pipeline.py       modèle Power BI, scorecard Excel, note PDF, données du tableau de bord
docs/               tableau de bord web (GitHub Pages) et note de préparation
tests/              tests unitaires et de bout en bout
```
