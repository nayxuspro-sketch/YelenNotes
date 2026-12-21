# Carnet de visites pédagogiques

<table>
  <tr>
    <td width="62" valign="middle"><img src="../resources/static/images/ovicloud-mark.png" alt="" width="48"></td>
    <td valign="middle"><strong>OVICLOUD NOTES</strong><br><sub>GUIDE FONCTIONNEL · FRANÇAIS</sub></td>
    <td align="right" valign="middle"><a href="GUIDES_OVICLOUD_FR.md">Tous les guides</a></td>
  </tr>
</table>

---

## Finalité et accès

**État de livraison :** MVP inclus dans la release publiée OviCloud Notes v1.8.33. Une recette métier avec les équipes pédagogiques reste recommandée.

Le **Carnet de visites pédagogiques** consigne les échanges d’accompagnement rattachés à une classe : date et objectif de la visite, points discutés, actions convenues, date de suivi éventuelle et état d’avancement. La fonction est disponible hors ligne sur les licences qui l’autorisent; les permissions RBAC et le périmètre d’établissement restent appliqués.

Les comptes autorisés à consulter une classe peuvent voir les comptes rendus associés à cette classe. Un enseignant affecté peut donc lire les éléments concernant sa classe et contribuer au suivi partagé. Les comptes dotés de la permission de création peuvent consigner une visite. Toute mise à jour du suivi est auditée. Il n’existe pas de suppression depuis l’interface.

## Saisir et suivre une visite

1. Ouvrez **Gestion pédagogique → Carnet de visites pédagogiques** et choisissez une classe de votre périmètre.
2. Saisissez la date, l’objectif convenu, les points discutés et les actions décidées ensemble. Une date de suivi peut être ajoutée.
3. Enregistrez et partagez le compte rendu. Il devient visible aux comptes autorisés pour la classe.
4. Dans le compte rendu, développez **Mettre à jour le suivi** pour modifier l’état (**À suivre**, **En cours**, **Réalisé**), la prochaine date ou le point de suivi partagé.

Les éléments initiaux d’une visite ne sont pas modifiables après enregistrement dans cette première version; le suivi peut être actualisé sans réécrire le compte rendu initial.

## Transparence et confidentialité

Le carnet sert à l’échange professionnel et au suivi d’actions convenues, **pas à l’évaluation, au classement ou à la sanction du personnel**. Les comptes rendus sont partagés avec les personnes disposant des droits sur la classe; ne consignez pas d’informations cachées ou non destinées aux personnes concernées.

N’inscrivez pas de nom, de note, de situation familiale ni aucune autre donnée personnelle d’élève. La fonction est volontairement rattachée aux classes et ne crée pas de dossier individuel d’élève. Les journaux d’audit consignent la création et les changements d’état de suivi sans recopier le contenu des échanges.

## Limites de cette première version

- Le carnet gère les visites et actions au niveau de la classe; il n’inclut pas encore de calendrier de rendez-vous, de notifications ou de pièces jointes.
- Le suivi expose un état courant et une note partagée; il ne remplace pas les procédures internes d’archivage de l’établissement.
- Les droits sont administrés par le RBAC et doivent être vérifiés par l’établissement avant de consigner des informations sensibles.
- Les essais automatisés couvrent les droits, la visibilité par classe, la création, le suivi et l’audit. Une recette avec des équipes pédagogiques reste nécessaire.
