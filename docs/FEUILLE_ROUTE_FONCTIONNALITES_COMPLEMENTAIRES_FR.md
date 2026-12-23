# Pistes complémentaires retenues — OviCloud Notes

Ce document mémorise les idées complémentaires retenues par l'utilisateur. Elles sont distinctes de la feuille de route initiale des cinq fonctionnalités, qui reste inchangée. Le planificateur multigrade, la bibliothèque pédagogique locale, le suivi de couverture du programme, la saisie QCM par photo et l'assistant de remédiation hors ligne sont développés en MVP. Le carnet de visites pédagogiques est maintenant développé en MVP sur la branche active; il reste à valider en recette métier et à intégrer dans une release publiée.

## 1. Planificateur de classes multigrades — MVP développé

Pour un enseignant qui gère plusieurs niveaux dans la même salle : rotations de groupes, temps d’autonomie, activités communes puis différenciées, emploi du temps imprimable. Répondre à une situation que les applications scolaires généralistes gèrent mal.

**MVP livré dans le dépôt :** création d'un plan daté pour au moins deux classes accessibles de la même année, ajout et modification de blocs horaires non chevauchants, activité commune, niveau accompagné par l'enseignant et tâches différenciées par classe, suppression d'un bloc/plan et impression. Accès limité aux classes autorisées par le RBAC; stockage local sans Internet. Tests automatisés dédiés réussis. La recette avec des enseignants et des classes multigrades réelles reste à faire. Guide : `docs/FONCTION_PLANIFICATEUR_MULTIGRADE_FR.md`.

## 2. Bibliothèque pédagogique locale partageable — MVP développé

Fiches, exercices, audios et guides liés aux notions du programme, consultables sans Internet. Classement par niveau et matière; import/export hors ligne de paquets ZIP par USB ou partage sur le réseau local. Le MVP prend en charge les PDF, images PNG/JPEG et audios MP3/WAV/OGG, le contrôle d'intégrité, les doublons, les droits RBAC et l'isolation par établissement. Il ne fournit ni synchronisation réseau automatique, ni signature des paquets, ni contrôle des licences de contenu : l'opérateur doit vérifier les droits de conservation et de partage ainsi que la confiance dans la source. Documentation : `docs/FONCTION_BIBLIOTHEQUE_PEDAGOGIQUE_FR.md`. Suite automatisée complète réussie (239 tests à l'état actuel). La recette métier avec les établissements, la validation du paquet ONEDIR installable et les contrôles prépublication restent à réaliser; la proposition initiale **1.6.0** a été remplacée par le candidat regroupé **1.7.0**.

## 3. Saisie des évaluations papier par photo — MVP développé

Créer des grilles QCM nominatives A-D de 5 à 30 questions, puis analyser hors ligne des photos JPEG/PNG; quatre QR répartis sur la page recalent la photo et trois repères au minimum doivent être visibles. Les réponses détectées, les cases vides ou multiples et leur confiance sont présentées à l’enseignant; aucune note n’est enregistrée sans correction/confirmation explicite. Une note existante exige un accord de remplacement et les saisies passent par le service de notes avec historique. La photo n’est pas conservée. Limite MVP : il s’agit d’OMR sur les grilles générées, pas de reconnaissance de texte manuscrit ni d’autres formulaires. Documentation : `docs/FONCTION_SAISIE_EVALUATIONS_PHOTO_FR.md`. La suite automatisée complète passe (239 tests à l'état actuel). La recette sur imprimantes, téléphones et copies réelles reste impérative avant publication; candidat regroupé proposé : **1.7.0**.

## 4. Suivi de la couverture du programme — MVP développé

Vue par année, classe et matière des notions non abordées, abordées ou à reprendre, réservée à la licence Multiposte Réseau. Les équipes saisissent leurs propres notions; l'indicateur ne constitue ni un programme officiel préchargé ni un classement des enseignants. L'accès est limité au périmètre RBAC et les changements sont audités. Documentation : `docs/FONCTION_COUVERTURE_PROGRAMME_FR.md`. Tests automatisés dédiés réussis; la recette métier avec des enseignants reste à faire.

## 5. Carnet de visites et d’accompagnement pédagogique — MVP développé sur la branche active

Le MVP consigne hors ligne la date et l’objectif de la visite, les points discutés, les actions convenues et le suivi (état, prochaine date et note partagée). Les comptes rendus sont visibles aux personnes autorisées pour la classe; le contenu initial est immuable dans l’interface, les changements de suivi sont audités et aucun dossier individuel d’élève n’est créé. Le produit précise que l’outil sert à l’accompagnement, pas à la notation ou à la sanction. Documentation : `docs/FONCTION_CARNET_VISITES_PEDAGOGIQUES_FR.md`. Tests automatisés validés pour la release v1.8.33; une recette métier avec les équipes pédagogiques reste recommandée.

## 6. Assistant de remédiation pédagogique hors ligne — MVP développé

Réservé à la licence Multiposte Réseau. Des seuils explicites (< 50 % du barème ou baisse d'au moins 15 points) font apparaître des pistes d'activité adaptées au type de matière, avec des ressources de la bibliothèque locale correspondant au niveau et à la matière; les notions marquées « à reprendre » sont priorisées par correspondance textuelle exacte normalisée. Aucune décision, note ou intervention n'est automatisée, et aucune donnée n'est envoyée en ligne. Le RBAC limite l'analyse aux classes/matières autorisées et le téléchargement à la ressource réellement recommandée. Limites et règles : `docs/FONCTION_ASSISTANT_REMEDIATION_HORS_LIGNE_FR.md`. Une validation métier avec des enseignants et le contrôle du paquet Windows restent à faire avant publication.

## 7. Assistant de reprise après incident — MVP développé sur la branche active

Panneau de contrôle en lecture seule pour guider le diagnostic d’une panne serveur : intégrité du moteur actif, vérification de la dernière archive de sauvegarde, configuration et dernière exécution de la sauvegarde automatique, mode/port et diagnostic d’autodémarrage Windows. Il propose des étapes prudentes avant une intervention manuelle et ne lance aucune sauvegarde, restauration, suppression ou redémarrage. L’accès est réservé aux permissions d’administration des paramètres ou de consultation d’audit. Documentation : `docs/FONCTION_ASSISTANT_REPRISE_INCIDENT_FR.md`. Tests RBAC et non-mutation ajoutés; recette utilisateur terrain recommandée.
