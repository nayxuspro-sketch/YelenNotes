# Décision technique — licences en ligne et fonctionnement hors ligne

**Statut :** architecture retenue pour une mise en œuvre progressive. Ce document ne signifie pas que le service central ou le protocole de bail est déjà déployé.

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

- Le client vérifie le statut au démarrage et au plus toutes les 24 heures lorsqu'il peut joindre l'autorité.
- Un bail signé reste valable jusqu'à **30 jours** sans connexion. La révocation en ligne peut donc être différée au maximum jusqu'à la prochaine vérification; pour un poste complètement déconnecté, elle ne prend effet qu'après import d'un fichier signé ou échéance du bail.
- Un client sans bail valide ne reçoit pas un nouveau droit simplement parce que son horloge locale a été reculée. L'heure signée du serveur et le numéro de séquence sont conservés localement; le contrôle local reste une défense en profondeur, pas une horloge inviolable.
- Les postes sans Internet renouvellent leur bail au moyen d'une demande `.yreq` et d'une réponse `.ylease` transférées par USB. Le client vérifie la signature, le poste, le nonce et la séquence; les fichiers non signés ou plus anciens sont refusés.
- Les 30 jours sont une valeur de départ à valider avec les écoles pilotes. La durée devra être configurable par politique de licence, sans augmenter implicitement la durée d'un bail déjà émis.

## Droits distincts

Le droit d'utiliser l'application et le droit d'installer une mise à jour sont séparés :

1. Une échéance de maintenance ou un impayé de mises à jour suspend le droit de recevoir/appliquer des mises à jour; l'application existante continue à servir l'école.
2. Une révocation explicite du droit d'utilisation peut limiter les opérations après le bail et le délai de grâce, mais garde accessibles l'activation, le renouvellement, le diagnostic et les fonctions nécessaires à la sauvegarde/export.
3. Un paquet de mise à jour doit avoir sa signature éditeur **et** une autorisation de mise à jour liée au poste, au numéro de version et à l'empreinte du paquet. Les imports en ligne et hors ligne appliquent la même règle.

Aucun blocage ne doit effacer des données, désactiver les sauvegardes ou interrompre une migration en cours.

## Compatibilité et activation progressive

- Les licences actuellement émises restent en mode historique et ne déclenchent aucun appel réseau nouveau.
- Le nouveau format de licence/bail est activé seulement pour les nouvelles émissions ou après réémission par le Super Admin.
- L'URL d'autorité est une configuration explicite; aucune adresse de serveur n'est codée en dur. Une configuration invalide est détectée au diagnostic avant activation pour éviter une coupure silencieuse.
- Le mode strict ne sera activé en production qu'après disponibilité du service HTTPS, tests de restauration et validation sur un poste pilote. Tant que l'autorité n'est pas déployée, la révocation distante n'est pas considérée comme opérationnelle.

## Sécurité et limites

- Les requêtes ne contiennent aucune donnée d'élève, de note ou de finance; elles utilisent uniquement les identifiants techniques strictement nécessaires.
- Utiliser TLS avec validation de certificat, réponse signée, nonce aléatoire, limitation de débit et journalisation côté autorité.
- Le cache de bail est stocké dans les données persistantes du poste, séparément du dossier remplacé lors des mises à jour. La protection par ACL/DPAPI et TPM peut renforcer le stockage Windows lorsque disponible; elle ne rend pas inviolable un poste contrôlé par son administrateur local.
- Une machine totalement isolée ne peut pas recevoir une révocation à distance. Le délai hors ligne constitue donc une limite explicite de la politique, pas une garantie d'instantanéité.

## Vérifications avant activation

La suite de tests doit couvrir au minimum : licence historique inchangée; bail valide; statut révoqué/expiré; signature ou nonce invalide; réponse rejouée; poste différent; autorité indisponible; cache valide puis expiré; horloge reculée; renouvellement USB; poste sans Internet pendant toute la durée du bail; mise à jour signée sans autorisation; sauvegarde et récupération après expiration. Chaque scénario de refus doit conserver les données et laisser accessible la voie de renouvellement.
