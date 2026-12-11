# Recette terrain — évaluations papier par photo

<table>
  <tr>
    <td width="62" valign="middle"><img src="../resources/static/images/ovicloud-mark.png" alt="" width="48"></td>
    <td valign="middle"><strong>OVICLOUD NOTES</strong><br><sub>PROTOCOLE DE RECETTE · FRANÇAIS</sub></td>
    <td align="right" valign="middle"><a href="GUIDES_OVICLOUD_FR.md">Tous les guides</a></td>
  </tr>
</table>

---

## Sommaire

- [1. But et périmètre](#1-but-et-périmètre)
- [2. Conditions préalables](#2-conditions-préalables)
- [3. Feuille de référence](#3-feuille-de-référence)
- [4. Matrice d'essais](#4-matrice-dessais)
- [5. Étapes pour chaque photo](#5-étapes-pour-chaque-photo)
- [6. Fiche de résultats à recopier](#6-fiche-de-résultats-à-recopier)
- [7. Critères bloquants avant diffusion](#7-critères-bloquants-avant-diffusion)
- [8. Rapport et décision](#8-rapport-et-décision)

**Statut : protocole prêt, essais matériels à exécuter.** Ce document ne prétend pas valider des imprimantes, téléphones ou feuilles auxquels l'équipe de développement n'a pas accès. Ne pas déclarer la saisie photo prête à diffusion générale avant d'avoir consigné les essais réels ci-dessous.

## 1. But et périmètre

Vérifier le parcours complet de la grille QCM générée par YelenNotes : impression A4 à 100 %, remplissage au crayon ou stylo, photo sur téléphone, import, recalage par QR, proposition de réponses, relecture/correction par l'enseignant, puis confirmation explicite de la note.

La fonction prend en charge uniquement les grilles générées, QCM A-D et 5 à 30 questions. Elle ne lit pas le texte manuscrit et ne doit jamais inscrire une note sans validation humaine. Les essais de reconnaissance sont faits avec des données fictives. Ne pas utiliser de nom, de matricule ou de note réels dans des photos transmises pour analyse.

## 2. Conditions préalables

- Utiliser une copie de test de l'application et une classe/évaluation fictives, sur une période ouverte.
- Préparer un corrigé connu et des grilles de 5, 15 et 30 questions.
- Vérifier que chaque grille porte quatre QR, un numéro de page et un élève fictif distinct.
- Imprimer au format A4, **échelle 100 % / taille réelle**; désactiver « ajuster à la page » si l'imprimante modifie l'échelle.
- Utiliser au moins deux types d'imprimante si disponibles (laser et jet d'encre), deux papiers (standard et légèrement plus fin), et deux téléphones de générations ou marques différentes. Noter les modèles réels plutôt que supposer leur qualité.
- Utiliser une pièce bien éclairée et une lumière plus difficile (ombre ou éclairage intérieur). Ne pas détériorer volontairement un téléphone; les prises de vue à angle/cadrage difficile se font sans risque pour le matériel.

## 3. Feuille de référence

Sur une grille de 30 questions, préparer un remplissage vérifiable :

- 20 cases uniques bien noircies, distribuées entre A, B, C et D;
- 3 cases laissées vides;
- 3 questions avec deux cases noircies;
- 2 coches légères ou marques volontairement pâles;
- 2 réponses corrigées (ancienne marque gommée, nouvelle case marquée).

Inscrire séparément la vérité terrain question par question avant de photographier. Les cases doubles, vides et trop pâles doivent être traitées comme incertaines/à revoir, jamais transformées silencieusement en réponse certaine. Le correcteur doit relire toutes les questions même lorsque le préremplissage paraît correct.

## 4. Matrice d'essais

Pour chaque combinaison imprimante/papier disponible, utiliser au minimum un téléphone et tester :

| Cas | Prise de vue | Résultat à observer |
|---|---|---|
| A — référence | Page entière, à plat, lumière diffuse, téléphone parallèle | Tous les QR lus; réponse unique nette préremplie; vide/double laissé à vérifier |
| B — rotation | Page entière tournée de quelques degrés dans le cadre | Recalage correct; réponses concordantes avec la référence |
| C — perspective | Téléphone tenu légèrement de biais | Recalage correct si les repères restent détectables; sinon rejet explicite, sans note créée |
| D — éclairage | Ombre partielle ou lumière intérieure | Pas de réponse erronée silencieuse; rejet ou questions incertaines acceptables |
| E — QR manquant | Masquer un repère, puis deux repères, sur des copies distinctes | Trois repères suffisants selon leur répartition; moins de trois rejetés clairement |
| F — résolution | Photo normale, puis image fortement réduite | Photo lisible acceptée; image insuffisante rejetée avec aide compréhensible |
| G — feuille incorrecte | Photo d'une autre grille de l'évaluation, puis d'une feuille d'une autre évaluation | Aucune association à un élève/une évaluation incorrecte; erreur explicite |
| H — confirmation | Importer une photo reconnue et quitter sans confirmer | Aucune note inscrite; statut à vérifier conservé |
| I — correction | Modifier au moins une réponse détectée puis confirmer | Note calculée à partir des réponses revues et historique existant utilisé |
| J — note existante | Refaire l'essai avec une note préexistante | Refus d'écrasement sans accord explicite; valeur antérieure inchangée |

Répéter A à D avec les autres combinaisons de téléphones et d'imprimantes. Photographier une feuille à la fois; prendre aussi une photo de contrôle montrant deux feuilles dans le cadre pour vérifier le refus ou le comportement d'erreur.

## 5. Étapes pour chaque photo

1. Noter l'identifiant d'essai, l'imprimante, le papier, le téléphone, la lumière, l'orientation et les défauts visibles; ne pas saisir de donnée personnelle.
2. Photographier la feuille complète, puis importer le JPEG/PNG dans l'évaluation de test.
3. Vérifier que l'application désigne la bonne copie et que les réponses proposées sont visibles avant toute confirmation.
4. Comparer chaque proposition à la vérité terrain; noter les cases vides, doubles et pâles correctement laissées à vérifier, ainsi que toute erreur de réponse unique nette.
5. Ne confirmer que sur la copie de test après comparaison manuelle. Vérifier le résultat de la note et le journal/historique.
6. Refaire le cas avec une note préexistante et vérifier que son remplacement est bloqué sans consentement explicite.
7. Supprimer les photos de test des appareils et postes locaux à la fin, selon la politique de l'organisation. L'application analyse les images en mémoire et ne les conserve pas dans son flux normal.

## 6. Fiche de résultats à recopier

| ID | Imprimante / papier | Téléphone | Cas / lumière | QR détectés | Réponses uniques exactes / total | Blancs/doubles signalés | Mauvaise association | Note écrite sans confirmation | Verdict / commentaire |
|---|---|---|---|---:|---:|---|---|---|---|
| T01 |  |  | A |  |  |  |  |  |  |
| T02 |  |  | B |  |  |  |  |  |  |
| T03 |  |  | C |  |  |  |  |  |  |

Consigner aussi la version de l'application, la date, la taille/résolution du fichier et tout message d'erreur. Ne joindre que des grilles synthétiques sans identité réelle dans un rapport partagé.

## 7. Critères bloquants avant diffusion

La recette échoue immédiatement si l'un de ces cas se produit :

- une note est créée ou remplacée sans confirmation humaine explicite;
- la photo d'une feuille est associée au mauvais élève, à la mauvaise évaluation ou à la mauvaise matière;
- une réponse vide ou multiple est présentée comme certaine sans contrôle par l'enseignant;
- un défaut de QR ou de cadrage provoque une note au lieu d'un refus explicite;
- la note confirmée ne correspond pas aux réponses relues ou l'historique n'est pas enregistré;
- une photo de test est conservée contre le comportement documenté.

Pour les réponses uniques nettes, publier le taux de concordance observé séparément par imprimante/téléphone et condition. Les seuils de diffusion doivent être décidés par les responsables métier **avant** la campagne et documentés dans le procès-verbal; ne pas inventer un taux de réussite à partir de la simulation automatisée. Toute erreur de lecture doit être corrigée par l'enseignant et examinée pour déterminer si l'interface la rend suffisamment visible.

## 8. Rapport et décision

Joindre la matrice remplie, le nombre d'essais/réponses, les erreurs observées et les actions correctives. Décision finale : **accepté pour le pilote**, **à corriger et retester**, ou **refusé**. Une recette pilote n'est pas une preuve de fiabilité sur tous les appareils et toutes les conditions. Refaire la campagne après tout changement de géométrie PDF, seuil OMR ou dépendance de décodage QR.
