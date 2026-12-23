# Procédure de rotation compatible des clés de licence

**Version cible : OviCloud Notes v1.8.39** · Procédure réservée au Super administrateur

La clé privée historique de signature des licences a été exposée dans le dépôt public : elle est compromise et ne doit plus signer de licence ni de bail. La mise à jour Windows officielle et signée **v1.8.39** contient la nouvelle clé publique de confiance (`YELEN-PUB-20261222-215539-596A`) et permet de reconnaître les licences historiques au moyen d’un fichier de transition signé.

> **Important :** installer v1.8.39 ne suffit pas à activer l’édition Super Admin. La clé privée de remplacement n’est jamais incluse dans le paquet client et doit rester uniquement sur le véritable ordinateur Super Admin. La rotation ne doit pas effacer le registre, les licences ni les données scolaires.

## Avant de commencer

- Identifiez clairement l’installation Super Admin qui détient le registre faisant autorité et les postes clients qui utilisent les licences existantes. Un répertoire ou une instance de test ne devient pas la production parce qu’il affiche la même version.
- Faites une sauvegarde vérifiée des données et une sauvegarde protégée de la configuration. Gardez-les séparées; n’éditez jamais `alembic_version` manuellement.
- Installez le paquet de mise à jour Windows officiel **v1.8.39** depuis la release OviCloud Notes et laissez l’application vérifier sa signature avant son application. N’extrayez pas le paquet manuellement.
- Préparez la nouvelle paire et le fichier `legacy_license_allowlist.json` à partir d’une copie vérifiée du registre faisant autorité, avec une version dont la provenance de l’outil de préparation est connue. Protégez le dossier de préparation par des ACL Windows restrictives et le chiffrement du disque.

## Activer l’autorité Super Admin

1. Arrêtez proprement l’application Super Admin.
2. Depuis le dossier de préparation protégé, copiez ensemble `yelen_deployment_edition.json` et `yelen_publisher_pub.json` dans le dossier `config` de **l’installation Super Admin réelle**. Ne copiez jamais `yelen_deployment_edition.json` dans un paquet client, sur un poste d’école, dans le dépôt ou dans une sauvegarde non protégée.
3. Redémarrez l’application et ouvrez **Administration & Sécurité → Licences d’utilisation**. Confirmez les badges « Licence de déploiement » et « Version de déploiement », ainsi que l’identifiant de la nouvelle clé.
4. En cas d’identifiant inattendu, d’avertissement de clé compromise ou de paire non reconnue, n’émettez rien. Arrêtez-vous et vérifiez la provenance des fichiers et la sauvegarde; ne régénérez pas une paire à l’aveugle.

## Migrer les installations clientes existantes

Pour **chaque installation cliente qui doit continuer à reconnaître une ancienne licence** :

1. Appliquez le paquet officiel v1.8.39 et vérifiez que la mise à jour s’est terminée sans erreur.
2. Depuis l’écran d’activation, importez le fichier signé `legacy_license_allowlist.json` préparé pour le registre concerné. Ce fichier ne donne aucun droit de licence nouveau : il reconnaît uniquement les licences historiques répertoriées.
3. Vérifiez le message de réussite et l’ouverture normale de l’application avec la licence déjà installée. En cas d’échec, ne supprimez ni ne remplacez la licence ou les données; conservez le message d’erreur et faites vérifier le fichier de transition.

L’import d’une allowlist sur le Super Admin ne prouve pas que les autres postes clients l’ont importée. Ne réutilisez pas un résultat de test comme preuve de migration d’un poste de production.

## Reprendre les émissions

Reprenez l’émission uniquement quand les conditions suivantes sont réunies :

- le véritable Super Admin affiche l’édition de déploiement et le nouvel identifiant de clé attendu;
- chaque installation cliente concernée utilise v1.8.39 ou une version compatible ultérieure et a reconnu sa licence historique après import de l’allowlist;
- aucun écran n’indique que la clé active est compromise et les sauvegardes restent disponibles.

Émettez ensuite les nouvelles licences avec l’instance Super Admin vérifiée uniquement. **N’utilisez jamais l’ancienne clé compromise**, même pour un bail ou une opération hors ligne. Gardez les fichiers privés chiffrés et accessibles aux seuls administrateurs autorisés. Le port ou le dossier d’une copie de test ne doit pas servir à des émissions réelles.

## Protection des données

La migration de confiance ne remplace ni la licence déjà installée ni les données scolaires. Elle ajoute une autorisation de validation des seules licences historiques. N’effacez pas la base, ne déplacez pas les données, n’exécutez pas de migration de schéma manuelle et ne restaurez pas une sauvegarde sur la production pour résoudre une erreur de licence.
