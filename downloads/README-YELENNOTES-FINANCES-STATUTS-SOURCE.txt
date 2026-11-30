PATCH SOURCE — GESTION FINANCIÈRE ET STATUTS ÉLÈVES

Cette archive regroupe les fichiers source des statuts multiples, du contrôle « Scolarité obligatoire » et du module financier lié aux élèves. Elle comprend aussi une correction de reprise : si une migration SQLite précédente a été interrompue et a laissé `_alembic_tmp_student_statuses`, le lancement suivant retire cette table temporaire orpheline uniquement lorsque la table d'origine est encore présente, puis relance la migration.

Avant application, faites une copie de sauvegarde du dossier de données et de la base. Ce n'est PAS un installateur Windows ni un paquet reconnu par « Mises à jour ». Pour l'appliquer à un projet source, remplacez les fichiers correspondants et exécutez les migrations Alembic dans l'ordre.

La publication comme mise à jour installable nécessite le processus officiel de build Windows et la signature Ed25519.
