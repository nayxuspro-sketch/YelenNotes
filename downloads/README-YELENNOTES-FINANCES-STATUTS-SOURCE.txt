PATCH SOURCE — FINANCES ET STATUTS ÉLÈVES

Cette archive regroupe les sources du catalogue de statuts élèves, du contrôle « Scolarité obligatoire » et de la gestion financière.

Dans « Rubriques et catégories de frais », un montant total peut être défini pour chaque catégorie et chaque niveau scolaire, puis réparti en tranches. Le serveur refuse toute tranche qui ferait dépasser le total; le total ne peut pas non plus être réduit sous la somme des tranches déjà configurées. Les configurations existantes sont reprises par migration en calculant leur total à partir des tranches déjà enregistrées.

La migration inclut également la reprise sûre d'une tentative SQLite interrompue : elle retire `_alembic_tmp_student_statuses` uniquement si la table source est encore présente et ajoute la colonne des statuts sans reconstruire la table référencée.

Avant application, sauvegardez le dossier de données et la base. Cette archive est un PATCH SOURCE : ce n'est pas un installateur Windows ni un paquet accepté par le menu « Mises à jour ». Pour l'utiliser, remplacez les fichiers correspondants dans le projet source complet, puis laissez Alembic exécuter les migrations au lancement.

La création d'un installateur client exige le processus officiel de build Windows et la signature Ed25519.
