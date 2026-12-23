# Assistant de remédiation pédagogique hors ligne

<table>
  <tr>
    <td width="62" valign="middle"><img src="../resources/static/images/ovicloud-mark.png" alt="" width="48"></td>
    <td valign="middle"><strong>OVICLOUD NOTES</strong><br><sub>GUIDE FONCTIONNEL · FRANÇAIS</sub></td>
    <td align="right" valign="middle"><a href="GUIDES_OVICLOUD_FR.md">Tous les guides</a></td>
  </tr>
</table>

---

## Sommaire

- [Disponibilité et accès](#disponibilité-et-accès)
- [Règles explicites](#règles-explicites)
- [Pistes proposées](#pistes-proposées)
- [Impression de la fiche](#impression-de-la-fiche)
- [Contrôle humain et confidentialité](#contrôle-humain-et-confidentialité)
- [Limites MVP](#limites-mvp)
- [Recette](#recette)

## Disponibilité et accès

Cette fonction est réservée à une licence **Multiposte Réseau valide**; les surcharges de matrice ne peuvent pas l'activer en Monoposte. Elle est visible aux comptes qui ont déjà le droit `grades.view`, et les classes/matières restent limitées par le RBAC et les affectations de l'utilisateur. Les enseignants réseau voient seulement les classes et matières qui leur sont attribuées.

## Règles explicites

L'assistant réutilise les notes numériques calculées par YelenNotes et présente les règles qui ont produit chaque repère :

1. note inférieure à **50 % du barème de référence**;
2. baisse d'au moins **15 points de pourcentage** entre la période choisie et la précédente, pour le même élève et la même matière.

Les absences et retards ne déclenchent jamais de repère et ne sont pas utilisés pour expliquer un résultat. Si le compte possède `absences.view`, que la licence autorise le suivi des absences et que les dates permettent une fenêtre fiable, le nombre d'événements `ABSENCE` et `RETARD` enregistrés pour l'élève peut s'afficher comme contexte dans la période choisie (ou l'année scolaire si la période n'est pas datée). Aucune justification textuelle n'est interprétée. Le contexte n'est pas affiché aux comptes sans ce droit; si aucune plage de dates fiable n'existe, il est omis. Les dispenses et notes manquantes restent exclues des seuils. Si aucun seuil n'est franchi, la page le dit sans conclure que tous les apprentissages sont acquis. Les seuils sont des repères de tri à discuter, pas une mesure diagnostique.

## Pistes proposées

Pour chaque repère, le système propose des étapes non prescriptives selon la matière (expliquer une démarche, travailler un court texte, ou vérifier une notion par un exemple et des exercices progressifs). Lorsqu'une notion de la couverture est explicitement marquée « à reprendre », une notion est indiquée comme point de départ; cela reflète une saisie de l'équipe et non une déduction à partir des notes ou absences. En présence d'événements d'absence ou de retard visibles, la piste invite simplement l'enseignant à vérifier avec l'élève si une consigne ou notion doit être reprise, sans présumer de cause. Les ressources pédagogiques ne sont suggérées que si leur établissement, matière et niveau concordent avec la classe. Une notion signalée « à reprendre » dans le suivi de programme est priorisée par correspondance exacte après normalisation des accents; les ressources générales sans notion étiquetée sont indiquées comme telles. Aucune correspondance approximative ou inférence IA n'est présentée comme certaine.

Un téléchargement déclenché depuis l'assistant est restreint à la ressource effectivement recommandée pour une classe accessible et une période sélectionnée; l'accès générique à la bibliothèque n'est pas accordé par ce seul lien.

## Simulateur pédagogique hypothétique

Sur **Progression & remédiation**, le panneau **Jumeau pédagogique · Simulation** permet de choisir un gain hypothétique de **0 à 50 points de pourcentage**. Le calcul porte séparément sur les résultats numériques actuellement sous **50 %** du barème de référence et affiche, pour chaque matière, les situations qui atteindraient le seuil après ce gain. Le résultat simulé est plafonné à 100 %. Les absences, dispenses, cellules non saisies et matières sans barème de référence positif sont exclues.

Il s’agit uniquement d’un scénario arithmétique choisi par l’enseignant, et non d’une prédiction de l’effet d’une activité ou d’une remédiation. Aucun résultat simulé n’est enregistré et aucune note réelle n’est modifiée. L’enseignant interprète les résultats avec son jugement professionnel.

## Impression de la fiche

Après avoir choisi une classe et une période, le bouton **Imprimer la fiche** ouvre la boîte d'impression du navigateur. La fiche A4 présente l'identité OviCloud, la classe, l'année, la période et la comparaison disponibles, les seuils explicites, puis pour chaque élève concerné le repère observé, la piste d'activité, les ressources locales concordantes et des lignes pour noter le suivi pédagogique. En l'absence de repère, une fiche de synthèse « aucun seuil franchi » peut également être imprimée. L'impression reste une copie de travail à conserver dans un espace réservé aux personnes autorisées.

## Contrôle humain et confidentialité

L'enseignant vérifie les notes, la situation et la pertinence des propositions, puis choisit lui-même s'il réalise une activité. L'assistant ne modifie aucune note, ne crée pas de plan d'action enregistré, ne classe pas les élèves et n'envoie pas leurs données sur Internet. Les règles et correspondances sont calculées localement à chaque consultation; aucune donnée d'analyse supplémentaire n'est conservée.

## Limites MVP

- Aucun programme de notions officiel n'est fourni; la qualité du suivi dépend de l'étiquetage local des ressources et des notions.
- Les étiquettes matière/niveau sont comparées après normalisation simple; les différences de vocabulaire ne sont pas devinées.
- Les pistes génériques ne remplacent ni l'observation de classe, ni un échange avec l'élève, ni l'expertise pédagogique.
- La fonction nécessite des résultats numériques et une licence Multiposte Réseau active; la comparaison n'existe qu'à partir de la deuxième période disponible.

## Recette

Les tests automatisés couvrent les seuils, les correspondances de ressources, le périmètre de classe, le téléchargement limité, le rendu réseau et le refus en Monoposte même en cas de surcharge administrative. Ils ne remplacent pas les essais métier avec des enseignants et ressources réelles.
