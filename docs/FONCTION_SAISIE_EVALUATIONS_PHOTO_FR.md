# Saisie d'évaluations papier par photo — MVP QCM

<table>
  <tr>
    <td width="62" valign="middle"><img src="../resources/static/images/ovicloud-mark.png" alt="" width="48"></td>
    <td valign="middle"><strong>OVICLOUD NOTES</strong><br><sub>GUIDE FONCTIONNEL · FRANÇAIS</sub></td>
    <td align="right" valign="middle"><a href="GUIDES_OVICLOUD_FR.md">Tous les guides</a></td>
  </tr>
</table>

---

## Sommaire

- [Principe](#principe)
- [Vérifier avant d'enregistrer](#vérifier-avant-denregistrer)
- [Limites et qualité attendue](#limites-et-qualité-attendue)
- [Parcours dans l'application](#parcours-dans-lapplication)
- [Données](#données)

## Principe

L'enseignant crée un QCM de 5 à 30 questions, choisit une bonne réponse parmi A, B, C et D pour chaque question, puis imprime une grille nominative pour chaque élève actif de la classe. Chaque page A4 porte quatre repères QR de recalage, dont le contenu est opaque et ne révèle ni nom ni matricule.

Après l'épreuve, photographiez une feuille entière avec au moins trois des quatre repères visibles. La lecture optique fonctionne hors ligne sur les photos JPEG et PNG, en orientation quelconque et avec une légère rotation/perspective. Le service contrôle le format, la taille (12 Mio maximum) et la résolution (20 mégapixels maximum). L'image est analysée en mémoire et n'est pas conservée. Les réponses proposées, leur niveau de noirceur et les cases vides ou multiples s'affichent dans l'écran de vérification.

## Vérifier avant d'enregistrer

La lecture automatique **ne donne jamais une note sans validation humaine**. L'enseignant relit chaque choix, corrige les sélections, puis confirme explicitement. Les cases non détectées, les cases multiples et les réponses laissées vides comptent comme incorrectes après cette vérification. La note est calculée proportionnellement au barème configuré pour la matière et passe par le service habituel de saisie des notes, qui conserve l'historique.

Si une note existe déjà pour cet élève, cette matière et cette période, le formulaire exige de cocher une confirmation de remplacement. Les contrôles de période ouverte, de classe, de matière, d'établissement et de permissions s'appliquent comme pour une saisie normale. Les créations, analyses et confirmations sont inscrites au journal d'audit.

## Limites et qualité attendue

Ce MVP reconnaît uniquement les cases A-D des grilles qu'il génère. Il ne lit pas le texte manuscrit, les réponses courtes, les autres formats de feuilles, ni les coches faites en dehors des cases. Il ne corrige pas un QCM : le corrigé est préparé par l'enseignant. Toute réponse incertaine doit être vérifiée.

La fiabilité réelle dépend de l'impression, du crayon, de l'éclairage, du cadrage et de l'appareil photo. Le test automatisé utilise des feuilles générées puis photographiées/simulées par rotation; il ne remplace pas la recette sur matériel réel. Le protocole et la fiche de résultats sont dans `docs/RECETTE_TERRAIN_EVALUATIONS_PHOTO_FR.md`. Des imprimantes, téléphones et copies réels sont nécessaires avant diffusion générale; consignez les essais et bloquez la diffusion en cas d'association erronée ou de note non confirmée. Pour de meilleurs résultats : imprimez à 100 %, noircissez une seule case avec un crayon foncé, posez la feuille à plat, photographiez toute la page sans ombre et gardez au moins trois QR lisibles.

## Parcours dans l'application

1. Ouvrez **Évaluations et notes → Évaluations papier par photo**.
2. Sélectionnez une classe, une période ouverte et une matière.
3. Donnez un titre, choisissez de 5 à 30 questions et saisissez le corrigé.
4. Téléchargez puis imprimez le PDF; chaque élève reçoit la page qui porte son nom.
5. Ouvrez l'évaluation, importez la photo d'une copie, contrôlez/corrigez les choix et confirmez la note.

## Données

La migration `v2a3b4c5d6e7` crée les évaluations, les feuilles et les réponses à relire. Seules les réponses détectées, les choix révisés, les niveaux de confiance et les états de confirmation sont conservés; aucune photo n'est écrite sur le disque. L'accès est limité aux enseignants et responsables autorisés pour la classe, la matière et la période concernées.
