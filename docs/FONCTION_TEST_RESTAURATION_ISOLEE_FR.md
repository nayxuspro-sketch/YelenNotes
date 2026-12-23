# Test isolé de restauration des sauvegardes

**État :** fonctionnalité v1.8.43; son utilisation dans une installation mise à jour nécessite le paquet Windows signé de la release officielle.

## Parcours SQLite

Dans **Administration & Sécurité → Sauvegardes**, l’action **Test isolé** fige une copie de l’archive, vérifie son manifeste, ses empreintes, l’intégrité du ZIP et la base, puis restaure la base SQLite dans un répertoire temporaire distinct. La copie temporaire est contrôlée avec `integrity_check` et `foreign_key_check`. Les ressources incluses sont également extraites dans le bac à sable pour vérifier leur lecture. Le répertoire temporaire est supprimé à la fin, y compris en cas d’échec.

Cette action n’appelle pas la restauration de production, ne crée pas de sauvegarde PRE_RESTORE et ne modifie ni la base active ni les fichiers actifs.

## Snapshots PostgreSQL

Pour une archive PostgreSQL, le système inspecte le snapshot JSONL hors connexion et vérifie sa structure, ses comptages et son empreinte. Il affiche explicitement qu’aucune restauration PostgreSQL réelle n’a été faite. Le résultat n’est pas présenté comme une preuve de restauration PostgreSQL; un tel essai exige une instance PostgreSQL jetable correctement isolée.

## Limites et sécurité

Le contrôle porte sur une copie temporaire locale. Il n’applique pas les migrations de l’application et ne teste pas une restauration sur un autre ordinateur. Garder une sauvegarde vérifiée séparée avant toute restauration de production. L’essai isolé ne remplace ni le contrôle des procédures de reprise ni une recette avec les moyens de déploiement réels.
