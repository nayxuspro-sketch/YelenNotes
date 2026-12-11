# Pistes complémentaires retenues — OviCloud Notes

Ce document mémorise les cinq idées complémentaires demandées par l'utilisateur. Elles sont distinctes de la feuille de route initiale des cinq fonctionnalités, qui reste inchangée. Développement commencé sur la première piste : le planificateur multigrade. Les quatre autres restent des propositions planifiées, non développées.

## 1. Planificateur de classes multigrades — MVP développé

Pour un enseignant qui gère plusieurs niveaux dans la même salle : rotations de groupes, temps d’autonomie, activités communes puis différenciées, emploi du temps imprimable. Répondre à une situation que les applications scolaires généralistes gèrent mal.

**MVP livré dans le dépôt :** création d'un plan daté pour au moins deux classes accessibles de la même année, ajout et modification de blocs horaires non chevauchants, activité commune, niveau accompagné par l'enseignant et tâches différenciées par classe, suppression d'un bloc/plan et impression. Accès limité aux classes autorisées par le RBAC; stockage local sans Internet. Tests automatisés dédiés réussis. La recette avec des enseignants et des classes multigrades réelles reste à faire. Guide : `docs/FONCTION_PLANIFICATEUR_MULTIGRADE_FR.md`.

## 2. Bibliothèque pédagogique locale partageable — MVP développé

Fiches, exercices, audios et guides liés aux notions du programme, consultables sans Internet. Classement par niveau et matière; import/export hors ligne de paquets ZIP par USB ou partage sur le réseau local. Le MVP prend en charge les PDF, images PNG/JPEG et audios MP3/WAV/OGG, le contrôle d'intégrité, les doublons, les droits RBAC et l'isolation par établissement. Il ne fournit ni synchronisation réseau automatique, ni signature des paquets, ni contrôle des licences de contenu : l'opérateur doit vérifier les droits de conservation et de partage ainsi que la confiance dans la source. Documentation : `docs/FONCTION_BIBLIOTHEQUE_PEDAGOGIQUE_FR.md`. Suite automatisée complète réussie (231 tests). La recette métier avec les établissements, la validation du paquet ONEDIR installable et les contrôles prépublication restent à réaliser; version candidate proposée : **1.6.0**.

## 3. Saisie des évaluations papier par photo — à planifier

Créer des grilles de réponses imprimables, puis les photographier pour préremplir la correction hors ligne. L’enseignant vérifie et corrige les erreurs avant enregistrement. La fiabilité devra être évaluée avec les appareils et feuilles réellement utilisés.

## 4. Suivi de la couverture du programme — MVP développé

Vue par année, classe et matière des notions non abordées, abordées ou à reprendre, réservée à la licence Multiposte Réseau. Les équipes saisissent leurs propres notions; l'indicateur ne constitue ni un programme officiel préchargé ni un classement des enseignants. L'accès est limité au périmètre RBAC et les changements sont audités. Documentation : `docs/FONCTION_COUVERTURE_PROGRAMME_FR.md`. Tests automatisés dédiés réussis; la recette métier avec des enseignants reste à faire.

## 5. Carnet de visites et d’accompagnement pédagogique — à planifier

Consigner hors ligne les visites de conseil pédagogique, les points discutés, les actions convenues et leur suivi. Prévoir transparence, droits d’accès et finalité d’accompagnement plutôt que de sanction.
