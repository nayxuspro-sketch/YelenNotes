# Couverture du programme — OviCloud Notes

<table>
  <tr>
    <td width="62" valign="middle"><img src="../resources/static/images/ovicloud-mark.png" alt="" width="48"></td>
    <td valign="middle"><strong>OVICLOUD NOTES</strong><br><sub>GUIDE FONCTIONNEL · FRANÇAIS</sub></td>
    <td align="right" valign="middle"><a href="GUIDES_OVICLOUD_FR.md">Tous les guides</a></td>
  </tr>
</table>

---

Le suivi de couverture aide l'enseignant à planifier les apprentissages par **année scolaire, classe et matière**. Il fonctionne localement, sans connexion Internet, et nécessite une licence **Multiposte Réseau**.

## Utilisation

1. Ouvrir **Organisation pédagogique → Couverture du programme**.
2. Choisir l'année et la classe.
3. Ajouter les notions à suivre, une par matière. Elles sont saisies par l'équipe pédagogique; aucun programme national n'est présupposé.
4. Mettre à jour l'état de chaque notion au fil de l'année :
   - **Non abordée** : prévue ou enregistrée, mais pas encore enseignée;
   - **Abordée** : enseignée; la date de dernière séance est conservée;
   - **À reprendre** : déjà abordée, à renforcer ou réexpliquer.
5. Ajouter au besoin un repère court, par exemple une page de manuel ou un exercice.

Le tableau présente les nombres de notions dans chaque état et une progression descriptive des notions marquées « Abordée ». Au primaire, **Imprimer la fiche de classe** produit une fiche A4 paysage avec toutes les matières et les visas du titulaire et du responsable de cycle défini dans les paramètres. Au post-primaire et au secondaire, choisissez une matière dans le sélecteur puis **Imprimer la matière** : la fiche ne contient que cette matière et affiche les visas de son enseignant et du responsable de cycle. Le tableau imprimé distingue clairement la notion, son état, la date de dernière séance et le repère pédagogique; les fiches comportent aussi l'en-tête de l'établissement, la classe, le cycle, l'année et les numéros de page. Cette proportion porte uniquement sur les notions que l'équipe a ajoutées; elle n'est ni une mesure officielle de maîtrise des élèves ni un classement d'enseignants.

## Accès et conservation

Les utilisateurs ne voient que les classes de leur périmètre. Un enseignant limité par classe ne peut modifier que ses classes affectées; dans une classe post-primaire/secondaire limitée par matière, il ne modifie que sa matière assignée. Une année clôturée est en lecture seule. Les changements sont enregistrés dans le journal d'audit.

Les données sont conservées dans la base scolaire locale et suivent les sauvegardes habituelles. La migration de base ajoute la table de suivi sans modifier les résultats, inscriptions ou bulletins existants.

## Limites de cette première version

- La liste des notions est saisie par l'école; aucune progression officielle n'est préchargée.
- Le suivi ne génère pas automatiquement de leçons ni de plans de remédiation.
- Il ne compare pas les enseignants entre eux et n'évalue pas la maîtrise individuelle des élèves.
