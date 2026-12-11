# Communication familiale adaptée au faible réseau — OviCloud Notes

<table>
  <tr>
    <td width="62" valign="middle"><img src="../resources/static/images/ovicloud-mark.png" alt="" width="48"></td>
    <td valign="middle"><strong>OVICLOUD NOTES</strong><br><sub>GUIDE FONCTIONNEL · FRANÇAIS</sub></td>
    <td align="right" valign="middle"><a href="GUIDES_OVICLOUD_FR.md">Tous les guides</a></td>
  </tr>
</table>

---

## Sommaire

- [Périmètre et état](#périmètre-et-état)
- [Consentement et contenu](#consentement-et-contenu)
- [Configuration SMSGate local](#configuration-smsgate-local)
- [File et statuts](#file-et-statuts)
- [Déclenchement et périmètre](#déclenchement-et-périmètre)

## Périmètre et état

OviCloud Notes prépare les notifications dans une file locale hors ligne. Leur envoi est une action manuelle : après lecture de l'aperçu, un opérateur confirme l'envoi à SMSGate Local Server sur Android. Il n'y a ni envoi automatique quand un appareil réapparaît, ni recours au cloud SMSGate.

L'intégration logicielle est couverte par des tests automatisés. **L'utilisateur confirme que sa configuration PC–téléphone avec SMSGate fonctionne et qu'un SMS réel a été envoyé puis reçu.** Cette confirmation valide le montage effectivement essayé par l'établissement; elle ne démontre pas la compatibilité d'autres modèles de téléphone, SIM, opérateurs ou modes de liaison. Le mode exact de connexion matériel n'étant pas documenté ici, ne pas généraliser la compatibilité USB ou Bluetooth.

## Consentement et contenu

- Le parent choisit séparément les alertes de bulletin disponible et d'absence dans son espace. L'école peut consigner hors ligne un choix explicitement recueilli auprès de la famille.
- Les catégories sont désactivées par défaut. Un numéro au format international est requis. Le retrait du consentement ou le changement de numéro annule les avis encore en attente et efface de ces lignes le numéro et le texte.
- Absence : « Absence de Awa le 25/11. » Le SMS contient le prénom usuel et la date, sans motif, appréciation ou autre détail sur l'élève.
- Bulletin : « Ecole : bulletin de Awa disponible au secretariat. » Le message signale uniquement la disponibilité du bulletin; aucune note, moyenne ou appréciation n'est transmise.
- Les messages sont limités à 160 caractères. Les événements d'absence et de bulletin sont dédoublonnés par destinataire et référence d'événement.

## Configuration SMSGate local

1. Sur le téléphone Android, installer et ouvrir SMSGate, activer son **Local Server** et définir/consulter ses identifiants. L'application doit rester active et autorisée à fonctionner en arrière-plan; Android peut arrêter son serveur pour économiser la batterie.
2. Le poste OviCloud Notes et le téléphone doivent pouvoir communiquer sur le même réseau local. Saisir dans **Administration & Sécurité → Communication familles** l'URL HTTP locale affichée/adressable, par exemple `http://192.168.42.129:8080`, le nom d'utilisateur et le mot de passe SMSGate.
3. Utiliser le bouton de test de disponibilité. Il appelle `/health` et **n'envoie aucun SMS**. Le test ne prouve ni la disponibilité de la SIM ni la remise d'un message.
4. Vérifier les avis dans la file, puis choisir explicitement l'action d'envoi pour chaque message. L'appel à `/message` ne se fait qu'après cette confirmation.

Le client OviCloud Notes refuse les noms d'hôte et adresses publiques, n'accepte que les adresses IPv4 privées/lien-local, refuse les redirections HTTP et ne fait aucun retry automatique. Le mot de passe SMSGate est chiffré au repos avec AES-GCM à partir de la clé secrète de l'installation OviCloud Notes. En revanche, l'API locale configurée ici utilise HTTP et l'authentification Basic : les identifiants ne sont pas chiffrés sur le réseau. N'utiliser que sur un réseau local de confiance, ne pas exposer le serveur SMSGate à Internet et ne pas publier ses identifiants.

La liaison USB/tethering n'est pas garantie par la documentation SMSGate consultée; Bluetooth n'est pas pris en charge par cette intégration. Ne pas présumer qu'un téléphone joignable en USB ou Bluetooth sera accessible par cette API.

## File et statuts

Les messages sont d'abord `PENDING_REVIEW`; l'opérateur peut les annuler. Après confirmation, le résultat est marqué `SUBMITTED` si SMSGate accepte la requête, `FAILED` en cas de refus certain, ou `UNKNOWN` si la connexion est interrompue sans résultat fiable. `SUBMITTED` signifie accepté par l'API locale, pas remis au destinataire. Pour `UNKNOWN`, vérifier l'historique du téléphone avant toute décision : OviCloud bloque le nouvel envoi afin d'éviter un doublon. Aucun retry automatique n'est fait.

Le texte et le numéro sont effacés de la ligne après acceptation ou échec définitif; une référence et un état restent pour le suivi et la prévention des doublons. La file d'attente, les préférences et la configuration sont locales à l'établissement. Protéger le poste et ses sauvegardes; ne pas exporter la file sans motif. Les journaux d'audit ne recopient ni numéro ni texte SMS.

## Déclenchement et périmètre

Un événement `ABSENCE` prépare un avis pour les parents actifs rattachés à l'élève et ayant accepté cette catégorie. Les retards et autres types d'événements ne génèrent pas de SMS. L'émission d'un bulletin prépare une notification de disponibilité pour les seuls parents ayant accepté les alertes de résultats. Aucun résultat scolaire n'est transmis.

L'absence d'Internet n'empêche pas la préparation ou la conservation locale des avis. Pour envoyer, le poste doit toutefois joindre le serveur local SMSGate et le téléphone doit pouvoir transmettre le SMS sur le réseau mobile. Ce fonctionnement et les éventuels frais opérateur sont à vérifier avec l'établissement et son appareil/SIM réels.
