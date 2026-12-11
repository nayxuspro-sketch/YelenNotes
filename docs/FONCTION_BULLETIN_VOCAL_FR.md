# OviCloud Notes — Résumé vocal des bulletins

<table>
  <tr>
    <td width="62" valign="middle"><img src="../resources/static/images/ovicloud-mark.png" alt="" width="48"></td>
    <td valign="middle"><strong>OVICLOUD NOTES</strong><br><sub>GUIDE FONCTIONNEL · FRANÇAIS</sub></td>
    <td align="right" valign="middle"><a href="GUIDES_OVICLOUD_FR.md">Tous les guides</a></td>
  </tr>
</table>

---

## Utilisation

Dans **Bulletins et résultats → Bulletins scolaires PDF**, choisissez un élève et affichez son bulletin périodique ou annuel. Si votre rôle autorise l’impression des bulletins, le bloc **Résumé vocal du bulletin** propose un texte court modifiable. Relisez-le, puis choisissez **Générer et télécharger le WAV**.

## Fonctionnement et limites

- La synthèse est effectuée localement par Windows PowerShell / `System.Speech`; aucun service cloud n'est appelé.
- Une voix française doit être installée dans Windows. En son absence, OviCloud Notes signale le problème au lieu de produire une voix d'une autre langue.
- Le résumé initial reprend l'identité de l'élève, la classe, la période ou l'année scolaire, la moyenne, le rang disponible et l'appréciation. Les observations du maître et du directeur ne sont pas ajoutées automatiquement.
- L'enseignant peut corriger le texte avant génération; le champ est limité à 1 500 caractères.
- Le WAV est généré à la demande dans un répertoire temporaire, envoyé au navigateur puis supprimé. L'application ne l'archive pas. Le fichier téléchargé reste sous la responsabilité de la personne qui le partage.
- Cette première version vise une voix française locale. Elle ne transcrit pas les messages vocaux et n'effectue aucun diagnostic pédagogique.

Cette fonctionnalité est incluse dans le code source de la branche de développement; elle n'est pas présente dans l'EXE OviCloud Notes v1.5.0.
