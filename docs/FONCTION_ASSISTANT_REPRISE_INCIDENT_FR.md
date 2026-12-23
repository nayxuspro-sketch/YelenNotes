# Assistant de reprise après incident — OviCloud Notes

> **État :** inclus dans la mise à jour officielle v1.8.42; utilisez l’asset signé uniquement pour une installation existante compatible.

## Objectif

L’assistant du tableau de bord rassemble des contrôles en lecture seule pour aider un responsable à décider des prochaines vérifications après une panne ou un incident. Il n’effectue jamais de réparation automatique.

## Contrôles affichés

- **Base active :** contrôle de connexion et d’intégrité du moteur utilisé par l’installation (SQLite ou PostgreSQL).
- **Dernière sauvegarde enregistrée :** vérification à la consultation de l’archive la plus récente connue, sans modifier l’historique ni l’état de vérification enregistré.
- **Sauvegarde automatique :** configuration active et date de dernière exécution connue par l’application. Cette information ne prouve pas à elle seule qu’une copie externe existe.
- **Autodémarrage Windows :** état du raccourci de la session Windows du serveur et dernier événement diagnostique disponible.
- **Instance :** mode et port configurés. L’ouverture de la page confirme que l’application répond à cette requête; elle ne vérifie pas l’accès depuis Internet ni la disponibilité d’autres postes du réseau.

Les détails de base et les chemins de fichiers ne sont pas affichés. Le panneau est accessible aux comptes disposant des permissions d’administration des paramètres, de gestion des paramètres ou de consultation d’audit.

## Parcours prudent

1. Confirmer le bon serveur, le mode et la base active.
2. Si le moteur répond, créer au besoin une sauvegarde manuelle depuis **Administration & Sécurité → Sauvegardes** et vérifier l’archive.
3. Conserver une copie séparée sur un support protégé/chiffré selon les règles de l’établissement.
4. Avant toute restauration, noter l’incident et consulter l’administrateur responsable. Une restauration peut remplacer les données actuelles par celles de l’archive.
5. Après une intervention humaine, contrôler à nouveau l’intégrité et créer une nouvelle sauvegarde vérifiée.

## Limites et sécurité

La page ne démarre aucune sauvegarde, ne restaure aucun fichier, ne redémarre pas le serveur et ne modifie aucune donnée. Le contrôle de la base et la vérification de la dernière archive sont déclenchés à l’ouverture de la page et peuvent prendre du temps sur une base ou une archive volumineuse. Un résultat positif n’est pas une garantie de récupération : il faut conserver des sauvegardes distinctes et tester périodiquement la procédure de restauration sur une copie.

Le diagnostic Windows concerne uniquement le compte Windows qui exécute le serveur. Le délai indiqué par le journal d’autodémarrage est mesuré depuis le déclenchement instrumenté du lanceur; ce n’est pas une mesure indépendante de l’heure de connexion Windows.
