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

## Message parlé en langue locale

Le formulaire permet d’ajouter après le résumé français un court message enregistré par l’enseignant. Si le navigateur autorise le micro, utilisez **Enregistrer** puis **Arrêter**; la durée est limitée à 30 secondes. Sinon, choisissez un fichier audio déjà enregistré sur l’appareil (10 Mio maximum). Cette solution de fichier est aussi adaptée aux postes clients du réseau local lorsque le navigateur bloque le micro sur une adresse HTTP non sécurisée.

Le navigateur assemble les deux pistes et télécharge un seul WAV. L’enregistrement local n’est pas joint à la requête envoyée au serveur et n’est pas stocké par l’application; il reste en mémoire dans le navigateur jusqu’à la fermeture de la page. Le navigateur doit pouvoir décoder le format audio sélectionné. Aucune transcription ni traduction n’est produite : l’enseignant parle lui-même dans la langue souhaitée et vérifie le fichier final avant de le partager.

**Cette extension est incluse dans la release publiée OviCloud Notes v1.8.34.** Les formats audio pris en charge dépendent du navigateur; une vérification sur les appareils courants de l’établissement reste recommandée.

## Fonctionnement et limites

- La synthèse française est effectuée localement par Windows PowerShell / `System.Speech`; aucun service cloud n'est appelé.
- Une voix française doit être installée dans Windows. En son absence, OviCloud Notes signale le problème au lieu de produire une voix d'une autre langue.
- Le résumé initial reprend l'identité de l'élève, la classe, la période ou l'année scolaire, la moyenne, le rang disponible et l'appréciation. Les observations du maître et du directeur ne sont pas ajoutées automatiquement.
- L'enseignant peut corriger le texte avant génération; le champ est limité à 1 500 caractères.
- Le WAV est généré à la demande dans un répertoire temporaire, envoyé au navigateur puis supprimé. L'application ne l'archive pas. Le fichier téléchargé reste sous la responsabilité de la personne qui le partage.
- Cette première version vise une voix française locale. Elle ne transcrit pas les messages vocaux et n'effectue aucun diagnostic pédagogique.

La génération du résumé français et l’ajout facultatif d’un enregistrement local sont inclus dans la release OviCloud Notes v1.8.34.
