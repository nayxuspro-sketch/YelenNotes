# Planificateur multigrade — OviCloud Notes

<table>
  <tr>
    <td width="62" valign="middle"><img src="../resources/static/images/ovicloud-mark.png" alt="" width="48"></td>
    <td valign="middle"><strong>OVICLOUD NOTES</strong><br><sub>GUIDE FONCTIONNEL · FRANÇAIS</sub></td>
    <td align="right" valign="middle"><a href="GUIDES_OVICLOUD_FR.md">Tous les guides</a></td>
  </tr>
</table>

---

## Ce que permet le MVP

Le planificateur aide à organiser des classes/niveaux réunis. Le plan journalier permet de saisir temps commun, groupe accompagné par l'enseignant et tâches adaptées par classe. L’assistant hebdomadaire de la v1.8.43 propose en lecture seule un canevas de lundi à vendredi à partir des dernières évaluations numériques disponibles et des notions enregistrées dans la couverture du programme. Les suggestions sont déterministes, sans noms ni scores individuels, et ne sont jamais enregistrées automatiquement. Les plans journaliers existants restent locaux et imprimables hors ligne.

## Accès et création

1. Ouvrir **Gestion pédagogique → Planificateur multigrade**. L'écran est visible aux comptes autorisés à consulter les classes.
2. Choisir l'année scolaire, saisir le titre et la date, puis sélectionner au moins deux classes actives accessibles pour cette année.
3. Ouvrir le plan créé et ajouter les blocs de la journée : début/fin, matière ou domaine, activité commune si besoin, classe accompagnée par l'enseignant et description de l'activité guidée.
4. Saisir les tâches prévues pour chaque niveau : travail autonome, exercice adapté ou autre consigne. Les champs par groupe sont facultatifs, mais chaque bloc doit contenir au moins une activité.
5. Ajouter ou modifier les séquences depuis la grille, relire le déroulement, puis utiliser **Imprimer** pour produire une version papier. Les blocs qui se chevauchent sont refusés.

Le système refuse les horaires de fin antérieurs au début et les blocs qui se chevauchent. Un enseignant ne peut sélectionner que les classes pour lesquelles il a une affectation et les droits nécessaires. Les années clôturées sont consultables mais ne peuvent pas recevoir de nouveaux plans.

## Limites actuelles

Le canevas hebdomadaire est une proposition, pas un emploi du temps minuté : il ne crée ni blocs horaires ni plans journaliers enregistrés, et ne se duplique pas automatiquement. Il utilise la dernière période comportant des notes numériques accessibles, les règles explicites « sous 50 % du barème » ou « baisse d’au moins 15 points », et uniquement les thèmes communs effectivement saisis dans la couverture des classes. Sans données, il le signale au lieu d’inventer une progression. Il ne synchronise pas les plans entre écoles. L’enseignant vérifie et adapte les pistes avant de les utiliser. Une recette avec des classes multigrades réelles reste nécessaire.
