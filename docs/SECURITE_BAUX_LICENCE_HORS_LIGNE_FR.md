# Décision technique — licences en ligne et fonctionnement hors ligne

**Statut :** architecture retenue; un premier parcours opt-in de bail signé est maintenant présent dans le dépôt. L'hébergement central, la configuration de production et le déploiement client ne sont pas réalisés : la révocation distribuée n'est donc pas encore opérationnelle.

> **Alerte préalable :** une clé privée de déploiement valide est suivie dans le dépôt public. Elle doit être considérée comme compromise. Ne l'utilisez pas pour de nouvelles émissions de licences ou de baux, en ligne ou hors ligne. Le blocage logiciel préparé dans la branche de travail n'est pas encore présent dans les versions déjà distribuées : sur ces versions, l'administrateur doit suspendre manuellement les nouvelles signatures. La rotation devra préserver la validation des licences déjà installées; ne désactivez pas les installations existantes et ne supprimez aucune donnée pendant cette préparation. Voir le [guide d'hébergement sans frais](HEBERGEMENT_AUTORITE_LICENCE_SANS_FRAIS_FR.md).

## Objectifs

- Maintenir le fonctionnement scolaire local sans Internet.
- Transmettre une révocation aux postes connectés avec un délai borné.
- Permettre le renouvellement et la révocation hors ligne par échange de fichiers signés.
- Ne jamais supprimer, chiffrer ni rendre inexportables les données scolaires à la suite d'un incident de licence.
- Préserver le comportement des licences déjà émises jusqu'à leur renouvellement explicite.

## Décision

Utiliser une **autorité centrale de licences** et des **baux signés, liés à une licence et à une empreinte matérielle**. Les clients prennent l'initiative des échanges HTTPS; aucune connexion entrante depuis Internet vers une école n'est nécessaire. La clé privée de l'autorité est conservée côté éditeur, séparée de la clé de signature des mises à jour. Les clients n'embarquent que la clé publique.

Une réponse signée contient au minimum : le numéro de licence, l'empreinte du poste, un identifiant de clé, un nonce de requête, le statut, les droits accordés, l'heure de l'autorité, une échéance de bail et un numéro de séquence. Le client vérifie la signature, le nonce, l'empreinte, la licence, l'échéance et la séquence avant d'enregistrer le bail.

## Politique de renouvellement proposée

- En mode opt-in, le client vérifie l'autorité pendant l'évaluation de licence; un résultat réseau est réutilisé en mémoire pendant 15 minutes au plus. Le bail lui-même reste valable jusqu'à **30 jours** sans connexion par défaut.
- La durée est configurable dans `[licensing] lease_days` (1 à 30 jours); les réponses négatives durent 1 à 6 heures (`negative_lease_hours`). La révocation en ligne peut être différée jusqu'à la prochaine synchronisation; un poste complètement déconnecté ne la reçoit qu'après import d'une réponse ou échéance du bail.
- Un client sans bail valide ne reçoit pas un nouveau droit simplement parce que son horloge locale a été reculée. L'heure signée du serveur et le numéro de séquence sont conservés localement; le client refuse une réponse signée dont la séquence est inférieure à celle du dernier bail enregistré. Ce contrôle reste une défense en profondeur, pas une horloge inviolable.
- Le parcours actuel utilise deux fichiers JSON transférables par USB : demande `demande_bail_yelen.json` puis réponse `reponse_bail_yelen.json`. La demande contient la licence et un nonce aléatoire; le client consomme le défi local après une réponse signée valide afin d'empêcher son rejeu sur ce poste.
- Le client vérifie la signature RSA, le numéro de licence, l'empreinte, le nonce, la fenêtre temporelle et les droits. La durée maximale est contrôlée par le client; une configuration plus courte s'applique aux nouveaux baux sans prolonger rétroactivement les baux déjà émis.
- Le client compare les séquences signées aux baux précédemment enregistrés et refuse un retour en arrière détectable. Le stockage protégé matériellement reste à développer : un administrateur capable de restaurer le dossier de données peut aussi restaurer un ancien bail et son ancien repère. Le contrôle local demeure best-effort.

## Droits distincts

Le droit d'utiliser l'application et le droit d'installer une mise à jour sont séparés :

1. Les nouveaux jetons de licence portent un droit signé `rights.updates` distinct du droit `rights.use`; le formulaire d'émission le laisse désactivé par défaut. En mode autorité, la page et l'application des mises à jour exigent ce droit; les licences historiques restent valides pour l'utilisation mais n'obtiennent pas implicitement ce droit lors de l'activation des baux.
2. Une révocation explicite du droit d'utilisation est appliquée par la réponse signée après synchronisation, tout en gardant accessibles l'activation, le renouvellement, le diagnostic et les fonctions nécessaires à la sauvegarde/export.
3. **À faire avant la mise en production :** l'autorisation de mise à jour doit aussi être liée au poste, au numéro de version et à l'empreinte du paquet. Aujourd'hui, les paquets conservent leur signature éditeur existante et le droit distinct est vérifié à l'entrée des routes de mise à jour; l'autorisation par paquet n'est pas encore implémentée.

Aucun blocage ne doit effacer des données, désactiver les sauvegardes ou interrompre une migration en cours.

## Compatibilité et activation progressive

- Pendant la migration, les anciennes licences ne sont admises sous la nouvelle clé que si leur jeton exact figure dans une allowlist de SHA-256 signée par la nouvelle clé. L'outil local `tools/prepare_license_key_rotation.py` construit cette liste depuis le registre; le fichier ne contient ni jetons de licence ni données d'élèves. L'import se fait par l'écran d'activation.
- Les licences actuellement émises restent acceptées par le vérificateur; sans URL d'autorité, elles ne déclenchent aucun appel réseau nouveau.
- Le bail est opt-in par `[licensing] authority_url` sur le client. Les nouvelles émissions peuvent définir le droit de mise à jour; une licence historique continue d'autoriser l'utilisation, mais n'autorise pas les mises à jour une fois le mode autorité activé, sauf réémission explicite avec ce droit.
- Le point d'émission `/licence/api/lease` reste désactivé par défaut et doit être activé séparément (`authority_enabled = true`) sur l'édition de déploiement. Aucune URL n'est codée en dur. Une URL invalide est refusée.
- Le mode strict ne sera activé en production qu'après disponibilité du service HTTPS, tests de restauration et validation sur un poste pilote. Tant que l'autorité n'est pas déployée, la révocation distante n'est pas considérée comme opérationnelle.

## Sécurité et limites

- Les requêtes ne contiennent aucune donnée d'élève, de note ou de finance; elles utilisent uniquement les identifiants techniques strictement nécessaires.
- Utiliser TLS avec validation de certificat, réponse signée, nonce aléatoire, limitation de débit et journalisation côté autorité.
- Le cache de bail est stocké dans les données persistantes du poste, séparément du dossier remplacé lors des mises à jour. La protection par ACL/DPAPI et TPM peut renforcer le stockage Windows lorsque disponible; elle ne rend pas inviolable un poste contrôlé par son administrateur local.
- Une machine totalement isolée ne peut pas recevoir une révocation à distance. Le délai hors ligne constitue donc une limite explicite de la politique, pas une garantie d'instantanéité.

## Hébergement sans abonnement

La stratégie d’auto-hébergement à coût récurrent nul, les limites réseau (ports/CGNAT) et le mode de repli par fichiers sont détaillés dans [HEBERGEMENT_AUTORITE_LICENCE_SANS_FRAIS_FR.md](HEBERGEMENT_AUTORITE_LICENCE_SANS_FRAIS_FR.md). Ce guide n’autorise pas une exposition publique avant la séparation de la clé d’autorité et des données scolaires.

## Vérifications avant activation

La suite de tests doit couvrir au minimum : licence historique inchangée; bail valide; statut révoqué/expiré; signature ou nonce invalide; réponse rejouée; poste différent; autorité indisponible; cache valide puis expiré; horloge reculée; renouvellement USB; poste sans Internet pendant toute la durée du bail; mise à jour signée sans autorisation; sauvegarde et récupération après expiration. Chaque scénario de refus doit conserver les données et laisser accessible la voie de renouvellement.
