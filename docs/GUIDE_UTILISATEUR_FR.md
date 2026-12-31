# Guide utilisateur — OviCloud Notes v1.8.66

<table>
  <tr>
    <td width="62" valign="middle"><img src="../resources/static/images/ovicloud-mark.png" alt="" width="48"></td>
    <td valign="middle"><strong>OVICLOUD NOTES</strong><br><sub>GUIDE UTILISATEUR · FRANÇAIS</sub></td>
    <td align="right" valign="middle"><a href="GUIDES_OVICLOUD_FR.md">Tous les guides</a></td>
  </tr>
</table>

---

## Sommaire

- [1. Découvrir et ouvrir une session](#1-découvrir-et-ouvrir-une-session)
- [2. Préparer l'année et l'établissement](#2-préparer-lannée-et-létablissement)
- [3. Comptes et permissions](#3-comptes-et-permissions)
- [4. Gérer les élèves](#4-gérer-les-élèves)
- [5. Saisir les notes](#5-saisir-les-notes)
- [6. Bulletins, relevés et décisions annuelles](#6-bulletins-relevés-et-décisions-annuelles)
- [7. Communication familiale par SMS — file locale et SMSGate](#7-communication-familiale-par-sms-file-locale-et-smsgate)
- [8. Sauvegarder, choisir et protéger le moteur de base de données](#8-sauvegarder-choisir-et-protéger-le-moteur-de-base-de-données)
- [9. Suivre la validité de la licence](#9-suivre-la-validité-de-la-licence)
- [10. Mise à jour et dépannage](#10-mise-à-jour-et-dépannage)

> Guide utilisateur OviCloud Notes v1.8.66. Lorsque l’asset signé v1.8.66 sera publié, téléchargez-le uniquement depuis la release officielle, faites une sauvegarde vérifiée et contrôlez la signature dans l’application avant son application.

**Édition française · Écoles primaires · Burkina Faso**

**Public :** direction, administration, enseignants et autres comptes autorisés.

**Fonctionnement :** application web locale, utilisable sans Internet sur un poste seul ou sur le réseau local de l'école.

> **À propos des captures et schémas.** Les captures PNG de ce guide montrent des données fictives en mode démonstration; n'utilisez pas leurs identifiants sur une installation réelle. Le visuel PostgreSQL est un schéma documentaire de la nouvelle carte, pas une capture d'un serveur réel. Les libellés peuvent légèrement varier selon la version.

## 1. Découvrir et ouvrir une session

Sur le poste serveur, après le premier lancement du lanceur choisi depuis un disque local fixe, le serveur démarre automatiquement à chaque ouverture de session Windows sans ouvrir le navigateur. En mode Monoposte, ouvrez `http://127.0.0.1:5000/`. En mode Multiposte Réseau, ouvrez depuis chaque poste client l'adresse IP du serveur, par exemple `http://192.168.1.10:5000`. Le dernier lanceur utilisé sur le serveur choisit le mode du prochain démarrage; un seul mode démarre à la fois. Le pare-feu du profil privé doit être autorisé pour le Multiposte.

![Connexion à OviCloud Notes — écran de démonstration](images/01-connexion.png)

Connectez-vous avec l'identifiant et le mot de passe individuels fournis par l'administrateur. Vérifiez l'adresse et l'identité de l'utilisateur avant de saisir des données. Le compte démo affiché dans cette capture est réservé aux essais sur la base fictive.

Après connexion, le tableau de bord présente l'école et l'année sélectionnée, l'effectif, les classes, l'équipe enseignante, les indicateurs de résultats et des raccourcis vers les tâches fréquentes.

![Tableau de bord OviCloud Notes — données fictives](images/02-tableau-de-bord.png)

La navigation latérale porte le logo OviCloud et regroupe les outils par domaines : pilotage, administration scolaire, vie scolaire et familles, organisation pédagogique, évaluations et résultats, finances, gouvernance et compte utilisateur. Depuis la v1.8.46, le tableau synoptique se trouve avec les bulletins et rapports, la bibliothèque dans l’organisation pédagogique et la communication familles avec la vie scolaire. Les menus et les actions visibles dépendent des permissions de votre compte et de la licence. Sur ordinateur, utilisez le bouton en haut de page pour réduire ou développer le menu; le groupe correspondant à la page courante s'ouvre automatiquement. Sur téléphone ou tablette, le bouton menu ouvre un panneau latéral que l'on peut fermer en touchant l'arrière-plan, en choisissant une page ou avec la touche Échap. Le sélecteur d'année en haut de page permet de travailler sur l'année active souhaitée.

## 2. Préparer l'année et l'établissement

Lors de la première utilisation d'une base vierge, créez ou vérifiez d'abord l'année scolaire et les périodes d'évaluation, puis les classes, les matières et les coefficients. Complétez les coordonnées et le logo de l'établissement. Vérifiez les noms de direction et les titulaires associés aux documents selon le cycle : chaque classe du primaire doit avoir au moins un titulaire; aucune classe du post-primaire et du secondaire ne doit porter le nom d'un enseignant comme titulaire de classe. Dans ces cycles, affectez les enseignants aux matières qu'ils enseignent, pas comme titulaires de classe.

Ordre de préparation recommandé :
1. **Administration scolaire → Établissement & Logo** : nom officiel, localité, CEB, contacts et logo.
2. **Administration scolaire → Années & Périodes** : année scolaire, date de référence de calcul de l'âge, trimestres/périodes et leur état.
3. **Organisation pédagogique → Gestion pédagogique → Classes & Titulaires** : classes, niveaux et direction. Au primaire, vérifiez qu'au moins un titulaire est associé à chaque classe; au post-primaire et au secondaire, n'associez aucun enseignant comme titulaire de classe. Les enseignants de ces cycles restent affectés à leurs matières.
4. **Matières & Barèmes** : disciplines, notes maximales et coefficients.
5. **Barèmes & Appréciations** : échelle de calcul, arrondi, règles d'absences/dispenses et libellés d'appréciation.
6. **Élèves & Inscriptions** : saisie individuelle ou import du modèle Excel fourni.

Une installation neuve peut proposer un assistant de première mise en service. Créez un mot de passe robuste et conservez-le dans un endroit sûr. Ne réutilisez pas un compte partagé entre plusieurs employés.

## 3. Comptes et permissions

Le Super administrateur/administre les paramètres globaux; le Directeur pilote l'établissement et les décisions pédagogiques; le Secrétaire gère notamment les inscriptions; l'Enseignant travaille sur les classes qui lui sont attribuées; le Comptable intervient dans les fonctions financières; le Surveillant suit les absences et la discipline; un compte Consultation ne dispose que des accès explicitement autorisés. Les rôles détaillés sont définis dans **Administration & Sécurité → Rôles & Permissions**. La matrice distingue maintenant les droits de consultation et de mise à jour de la couverture du programme, ainsi que l'accès à l'assistant de remédiation; elle affiche également les permissions des emplois du temps. Depuis la v1.8.7, les intitulés d'action restent visibles pendant le défilement vertical de la matrice, et la colonne des modules reste fixée lors du défilement horizontal. La v1.8.8 ajoute une permission distincte « Fiches vierges » dans la ligne Notes et la colonne Imprimer : décochez-la pour laisser un rôle consulter/saisir les notes sans imprimer de fiche vierge. La description de chaque permission apparaît dans la matrice; les rôles personnalisés n'obtiennent pas automatiquement cette nouvelle permission. Les évaluations papier par photo disposent de leur propre permission et exigent toujours une vérification humaine avant l'enregistrement. Le résumé audio d'un bulletin suit la permission d'impression; la vérification des signatures de bulletins reste réservée au Super administrateur. Le Directeur peut désormais consulter et installer les mises à jour officielles, selon les permissions RBAC dédiées et la licence active; les contrôles de signature des paquets restent obligatoires. L'autodémarrage Windows se configure au niveau du poste, pas dans les rôles. Ces droits se cumulent avec la licence et le périmètre des classes/établissements. Pour transférer des élèves, le compte doit aussi avoir la permission d’export (`students.transfer.export`) ou d’import (`students.transfer.import`). Un compte associé à un responsable de cycle dans les paramètres d’établissement reste soumis à ces permissions, puis sa portée est limitée aux cycles actifs associés; l’association ne lui donne aucun droit supplémentaire. Les droits peuvent être personnalisés : respectez les règles de l'établissement et accordez uniquement les accès nécessaires.

### Suspendre temporairement un établissement

Seul le **Super administrateur** peut suspendre un établissement. Dans **Administration & Sécurité → Rôles & Permissions → Établissements**, choisissez la date de fin et indiquez un motif (3 à 255 caractères), puis cliquez sur **Suspendre**. La suspension s'applique immédiatement : les utilisateurs concernés ne peuvent plus ouvrir de session et leurs sessions actives sont fermées à leur prochaine requête. Un utilisateur autorisé sur plusieurs établissements conserve l'accès à ses autres périmètres non suspendus. Le Super administrateur conserve son accès à l'administration.

La suspension expire automatiquement à la fin de la date choisie; aucune action de réactivation n'est requise. Pour rétablir l'accès avant cette échéance, cliquez sur **Lever la suspension** dans la même liste. La date, le motif, l'auteur et les changements de suspension sont consignés dans le journal d'audit. Vérifiez soigneusement l'établissement et la date avant validation.

Pour créer ou modifier un utilisateur, ouvrez **Administration & Sécurité → Comptes utilisateurs** (si vous en avez le droit), attribuez un identifiant unique, un rôle approprié et, lorsque requis, les classes ou établissements autorisés. Les nouveaux mots de passe doivent comporter au moins **12 caractères** (maximum 128); une phrase de passe est recommandée. Chaque personne doit conserver son compte; déconnectez-vous lorsque vous quittez le poste. En cas de perte de mot de passe, contactez l'administrateur de l'établissement.

## 4. Gérer les élèves

Ouvrez **Vie scolaire & Familles → Élèves & Inscriptions**. Sélectionnez l'année et la classe avant de rechercher ou d'ajouter un dossier.

Les nouveaux dossiers créés automatiquement reçoivent un matricule compact au format `EAA-NNN`, par exemple `E26-001` pour la première séquence de 2026. Au-delà de 999, le numéro s’allonge automatiquement. Les matricules existants ne sont pas convertis et restent utilisables; les saisies manuelles restent possibles.

![Liste des élèves fictifs — gestion des inscriptions](images/03-eleves-inscriptions.png)

Vous pouvez rechercher par nom, prénom ou matricule, filtrer les élèves, ouvrir un dossier ou créer une inscription. Pour une importation, téléchargez le modèle Excel depuis la page, respectez ses en-têtes et formats, puis utilisez **Importer Excel (.xlsx)**. Relisez le bilan d'importation et corrigez les lignes signalées avant de poursuivre. Contrôlez en particulier les dates de naissance, le sexe, la classe et les doublons.

Si un élève quitte l'école, utilisez la fonction de désactivation prévue plutôt que de supprimer son historique pédagogique. Les procédures de passage d'année et de redoublement sont accessibles depuis le module élèves : vérifiez chaque décision avant validation.

### 4.1. Consulter l’état par statut d’élève

Dans **Vie scolaire & Familles → Élèves & Inscriptions → État par statut d’élève**, choisissez l’année scolaire puis cliquez sur **Afficher**. La fiche présente, pour chaque classe accessible, les effectifs filles, garçons et total de chaque statut, ainsi qu’une synthèse annuelle. Utilisez **Imprimer la fiche** pour l’impression ou **Exporter Excel (.xlsx)** pour télécharger les deux feuilles de détail par classe et de synthèse annuelle.

Seules les inscriptions actives sont comptabilisées. Un élève associé à plusieurs statuts est compté dans chacun d’eux; les totaux par statut peuvent donc se chevaucher. Les effectifs uniques de chaque classe et de l’année sont présentés séparément. L’accès respecte les classes autorisées au compte connecté.

### 4.2. Transférer un élève vers un autre établissement

Le **Passeport scolaire · transfert** sert au changement d’établissement, quel que soit le cycle configuré. À l’école de départ, un compte autorisé choisit l’inscription active, confirme l’autorisation familiale ou administrative requise et crée un paquet `.ovt` chiffré et signé. Le système ne transmet que l’identité minimale, les inscriptions et les résultats des années scolaires clôturées; les coordonnées familiales, photos, absences, paiements et observations privées sont exclus. L’export ne supprime pas le dossier source. Si le compte est associé à un responsable de cycle, il ne peut exporter que les inscriptions des cycles actifs qui lui sont associés; cette limite est vérifiée par le serveur.

Transmettez le fichier, la phrase secrète (12 caractères minimum) et l’empreinte de l’école source par des canaux distincts. À l’école d’accueil, ouvrez **Vie scolaire & Familles → Élèves & Inscriptions → Passeport scolaire · transfert**, saisissez l’empreinte reçue séparément et la phrase secrète, puis examinez l’école source, l’identité et le parcours avant de choisir une classe active d’une année ouverte parmi les classes autorisées. Les cycles, niveaux et noms de classes n’ont pas à correspondre à ceux de l’école de départ. Si le compte est associé à un responsable de cycle, le serveur n’autorise que les classes des cycles actifs associés et bloque aussi une sélection directe d’une classe hors portée. L’import n’a lieu qu’après confirmation humaine; il crée un matricule local et une inscription d’accueil.

L’historique importé demeure en lecture seule, n’alimente ni les notes ni les moyennes locales, et reste consultable dans le dossier de l’élève par les comptes autorisés. Si une identité locale exactement correspondante existe déjà, l’import s’arrête : faites vérifier le dossier, aucune fusion automatique n’est proposée. La case d’autorisation conserve la trace de la déclaration du personnel mais ne remplace pas les démarches exigées par les règles de l’établissement. Voir [Passeport scolaire sécurisé](FONCTION_PASSEPORT_SCOLAIRE_FR.md) pour les étapes détaillées et la protection des clés.

En cas d’erreur d’inscription dans une classe **pendant la même année scolaire**, ouvrez la fiche de l’élève puis cliquez sur **Corriger la classe**. Choisissez la classe d’accueil et le numéro d’ordre (ou laissez-le vide pour l’attribution automatique). Si des notes ou des absences par matière existent, associez chaque matière source à celle de la classe cible et vérifiez la compatibilité des barèmes. L’inscription existante est déplacée sans changer son identifiant, ce qui conserve les notes, leur historique, les observations et les paiements; l’opération est journalisée. Une inscription ayant déjà une grille d’évaluation papier doit être traitée par l’administration avant ce déplacement.

## 5. Saisir les notes

Ouvrez **Évaluations et notes → Saisie des notes**, puis choisissez la classe, la période (elle doit être ouverte) et, si besoin, la matière. Les colonnes affichées dépendent de la matrice pédagogique de la classe.

![Grille de saisie des notes — classe fictive](images/04-saisie-des-notes.png)

- Entrez une valeur dans le barème indiqué pour la matière; le zéro numérique est une note réelle.
- `ABS` indique une absence, et `DISP` une dispense lorsque cette option est autorisée.
- Une cellule vide signifie **non saisie**, pas zéro. Elle peut rendre le dossier incomplet et l'élève non classé.
- Les raccourcis clavier indiqués au-dessus de la grille accélèrent la saisie; les flèches et Tab déplacent le curseur selon l'indication affichée.
- La page indique l'état d'enregistrement. Vérifiez cet indicateur et utilisez **Enregistrer toutes les notes** si nécessaire avant de quitter.

Saisissez uniquement les résultats vérifiés. Après la saisie, contrôlez les notes manquantes, les valeurs hors barème et les moyennes provisoires. L'historique des saisies aide à auditer les modifications.

Dans **Saisie et contrôle des notes**, ouvrez **Répartition des moyennes** pour produire une fiche A4 des effectifs par tranche, ventilés entre filles et garçons. Sélectionnez le trimestre et le cycle; la fiche présente ensuite chaque classe de ce cycle séparément. Ajoutez les intervalles avec leur moyenne minimale et maximale, puis affichez la répartition. Les bornes minimales sont incluses; les bornes maximales sont exclues, sauf celle de la tranche supérieure. Les tranches qui se chevauchent sont refusées. La fiche distingue les moyennes hors des tranches et les élèves dont la moyenne n’est pas exploitable.

### 5.1. Fiches de contrôle des moyennes et des notes pondérées — post-primaire et secondaire

Dans **Saisie et contrôle des notes**, pour une classe du **post-primaire et secondaire**, deux fiches distinctes sont disponibles :

- **Fiche de contrôle des moyennes** reprend les valeurs saisies élève par élève, dans chaque discipline et sur son barème. Elle n’applique pas les coefficients et ne calcule pas de total pondéré.
- **Fiche de contrôle des notes pondérées** affiche pour chaque matière la note ramenée au barème général et multipliée par son coefficient. La colonne **Total pondéré** additionne ces valeurs pour chaque élève. Les barèmes et coefficients figurent dans les en-têtes; les disciplines exclues de la moyenne générale, les cellules non saisies, absences et dispenses restent identifiées.

Les deux fiches sont mises en page en paysage pour faciliter la lecture et répètent les en-têtes si elles s’étendent sur plusieurs pages. En fin de chaque fiche, la date d’impression sert de date de signature, le lieu reprend **Localité / Ville** et le signataire est le responsable du cycle défini dans **Paramètres généraux de l’établissement**. Le titre du responsable apparaît d’abord, suivi d’un espace pour sa signature, puis de son nom et de son prénom. Si le lieu ou le nom du responsable n’est pas renseigné, complétez ces paramètres avant la signature.

### 5.2. Évaluations papier par photo — validation humaine obligatoire

Si votre compte et votre licence autorisent **Évaluations papier par photo**, choisissez d'abord la classe, la période, la matière et la grille QCM, puis importez la photo lisible de la feuille remplie. Vérifiez soigneusement les réponses détectées dans l'aperçu. **Aucune note n'est enregistrée à partir de la détection seule : vous devez vérifier et confirmer explicitement les réponses et les résultats avant l'enregistrement.** Corrigez toute lecture incertaine à la main. Les photos ne sont pas conservées après le traitement. Cette aide optique hors ligne ne remplace pas la correction ni la validation du personnel enseignant. Consultez [le guide détaillé des évaluations par photo](FONCTION_SAISIE_EVALUATIONS_PHOTO_FR.md).

### 5.3. Assistant de remédiation — licence Multiposte Réseau

L'**Assistant de remédiation** se trouve dans le groupe **Évaluations et notes** lorsque la licence Multiposte Réseau et vos permissions l'autorisent. Après avoir choisi la classe et la période, il signale les notes inférieures à 50 % du barème de référence ou une baisse d'au moins 15 points de pourcentage par rapport à la période précédente. Les absences et retards ne déclenchent pas de repère et n'expliquent pas un résultat; avec le droit `absences.view` et des dates fiables, leur nombre peut être présenté comme simple contexte, sans interpréter les justifications. Dispenses et notes non saisies ne déclenchent pas ces repères. Il propose des pistes et des ressources locales concordantes : ce sont des repères pédagogiques à vérifier, pas un diagnostic ni une décision automatique.

Sur la page **Progression & remédiation**, le panneau **Jumeau pédagogique · Simulation** permet de tester un gain hypothétique de 0 à 50 points sur les notes numériques actuellement sous 50 %. Les résultats indiquent, par matière, les cas qui franchiraient le seuil dans ce scénario. C’est un calcul arithmétique choisi par l’utilisateur, pas une prédiction de l’effet réel d’une remédiation; aucune note n’est modifiée et les absences, dispenses et cellules non saisies sont exclues.

Le bouton **Imprimer la fiche** ouvre l'impression du navigateur. Vérifiez le choix de classe/période avant impression et conservez la fiche dans un espace réservé aux personnes autorisées. Même si aucun seuil n'est franchi, une synthèse peut être imprimée. Les notes ne sont pas modifiées par l'assistant. Voir [le guide détaillé de l'assistant de remédiation](FONCTION_ASSISTANT_REMEDIATION_HORS_LIGNE_FR.md).

### 5.4. Carnet de visites pédagogiques

Dans **Gestion pédagogique → Carnet de visites pédagogiques**, choisissez une classe autorisée pour consulter les comptes rendus partagés ou consigner une visite si votre rôle dispose du droit de création. Notez la date, l’objectif, les points discutés, les actions convenues et, au besoin, une date de suivi. Les comptes rendus initiaux restent en lecture seule après leur création; les comptes autorisés peuvent actualiser l’état et la note de suivi. La création et les mises à jour sont auditées.

Le carnet sert à l’accompagnement et au dialogue, pas à noter ou sanctionner le personnel. Les comptes autorisés pour la classe peuvent consulter les éléments qui la concernent. N’y inscrivez aucun nom, résultat ou autre donnée personnelle d’élève. Consultez [le guide du carnet de visites](FONCTION_CARNET_VISITES_PEDAGOGIQUES_FR.md) pour les permissions et limites détaillées.

## 6. Bulletins, relevés et décisions annuelles

Dans **Résultats & Rapports → Bulletins scolaires PDF**, sélectionnez la classe, le type de bulletin (périodique ou annuel), la période et éventuellement un élève. Contrôlez l'aperçu avant impression, puis générez le PDF individuel, pour une sélection ou pour toute la classe. Pour les classes du **post-primaire et du secondaire**, le bulletin présente une analyse individuelle du travail et des recommandations pédagogiques générées localement à partir des résultats; le bloc de décision/signature est remplacé par le lieu et la date d’impression, le lieu provenant de **Localité / Ville** dans les paramètres généraux; le titre et le nom complet du responsable du cycle configuré apparaissent ensuite comme signataire. Depuis la v1.8.44, un espace est réservé entre le titre et le nom pour permettre la signature manuscrite. Le QR de vérification signé reste intégré au PDF. Au primaire, les observations et signatures existantes restent inchangées.

![Aperçu de bulletin scolaire fictif](images/05-bulletins-pdf.png)

Les **Relevés de notes**, le **Classement de mérite** et le **Tableau synoptique** proposent les synthèses correspondant aux filtres choisis. Vérifiez l'année, la période, la classe, les effectifs et les matières avant tout export PDF ou Excel. Les résultats incomplets ne doivent pas être interprétés comme des décisions définitives.

Dans un build qui intègre les bulletins vérifiables, chaque page de bulletin comporte un QR signé. Le Super Admin peut exporter la clé publique à remettre à la CEB par un canal de confiance et ouvrir le vérificateur hors ligne. Consultez [Bulletins vérifiables hors ligne](FONCTION_BULLETIN_VERIFIABLE_FR.md) avant de diffuser ces PDF.

Si l'option **Résumé vocal du bulletin** est présente et autorisée pour votre rôle/licence, relisez le texte proposé, corrigez-le si nécessaire puis générez le résumé avec une voix française installée sur Windows. Vous pouvez aussi enregistrer au micro un court message parlé dans la langue de votre choix, ou sélectionner un fichier audio existant. Le navigateur assemble les pistes et télécharge un seul WAV; l’enregistrement local n’est pas envoyé au serveur ni archivé. L’accès au micro dépend des permissions du navigateur et peut nécessiter une adresse sécurisée; le choix de fichier reste disponible sur le réseau local. Consultez [le guide du résumé vocal](FONCTION_BULLETIN_VOCAL_FR.md) pour les limites et précautions.

La **Proposition de fin d'année** récapitule les résultats annuels et peut afficher des propositions automatiques. Elles sont des aides à la décision pédagogique : l'autorité compétente doit examiner et valider les décisions définitives avant leur diffusion ou le passage d'année.

![Proposition annuelle — classe et élèves fictifs](images/06-proposition-fin-annee.png)

### 6.1. Gérer les emplois du temps — licence Réseau Multiposte uniquement

Le menu **Organisation pédagogique → Emplois du temps** est réservé aux installations disposant d'une licence **Réseau Multiposte** active. Le module couvre les classes du **primaire** et du **post-primaire et secondaire**; les autres cycles ne sont pas inclus.

1. Choisissez l'année scolaire, le cycle puis la classe.
2. Pour ajouter un cours, choisissez le jour (lundi à samedi), les heures de début et de fin, puis éventuellement la matière, l'enseignant et la salle. Une activité sans matière (récréation, étude, rassemblement…) peut aussi être ajoutée.
3. L'enregistrement refuse les horaires qui se chevauchent pour la classe, le même enseignant ou la même salle. Deux créneaux qui se touchent sans se chevaucher sont acceptés. Vérifiez le message et ajustez l'horaire ou l'affectation.
4. Les personnes autorisées peuvent modifier ou supprimer un créneau. Une année scolaire clôturée reste consultable, mais n'est plus modifiable.
5. Cliquez sur **Imprimer la semaine** pour obtenir une vue hebdomadaire propre à afficher ou partager dans l'établissement.

La direction et les comptes ayant les droits de gestion organisent les séances; les enseignants multipostes affectés consultent les emplois du temps de leurs classes autorisées. La semaine est récurrente pour l'année scolaire sélectionnée : ce module ne gère pas les remplacements ponctuels ni les calendriers de jours fériés.

## 7. Communication familiale par SMS — file locale et SMSGate

La page **Espace Parent / Tuteur** permet à chaque parent de choisir les avis qu'il souhaite recevoir : bulletin disponible et/ou absence. Un personnel autorisé peut consigner hors ligne le choix recueilli auprès de la famille dans **Vie scolaire & Familles → Communication familles**. Le consentement est désactivé par défaut; le numéro doit être saisi au format international.

Les événements créent des aperçus dans la file locale. L'envoi utilise SMSGate Local Server sur Android, après vérification de disponibilité et confirmation manuelle de chaque message. L'absence ne contient que le prénom et la date; le message de résultats annonce uniquement que le bulletin est disponible. Aucun chiffre ou appréciation n'est transmis. L'utilisateur confirme que sa configuration PC–téléphone a envoyé un SMS réel, qui a été reçu. Cette validation concerne le montage essayé et ne garantit pas d'autres appareils, SIM, opérateurs ou modes de liaison. Consultez [Communication familiale adaptée au faible réseau](FONCTION_COMMUNICATION_FAMILLES_FAIBLE_RESEAU_FR.md) pour les étapes, les précautions HTTP et les limites.

Dans **Espace Parent / Tuteur**, chaque période autorisée de l’enfant peut proposer le bouton **Fiche famille**. Il ouvre une synthèse imprimable sans classement ni diagnostic; le compte doit être rattaché à l’enfant et disposer des droits d’impression requis. Si SMSGate est configuré et que l’alerte de disponibilité des résultats a été choisie, la fiche affiche un brouillon SMS neutre à copier; elle n’envoie aucun SMS et ne transmet aucun détail de résultat. Voir [la documentation de la fiche](FONCTION_FICHE_SUIVI_FAMILIAL_FR.md).

## 8. Sauvegarder, choisir et protéger le moteur de base de données

Ouvrez **Administration & Sécurité → Sauvegardes SQLite**. Cette rubrique conserve son nom historique; elle affiche aussi le moteur actif et, au Super Admin, la configuration PostgreSQL.

![Capture de la page de sauvegardes en mode démonstration — données fictives](images/07-sauvegardes.png)

La capture ci-dessus est le repère visuel général de la page sauvegardes; elle ne montre pas le nouveau formulaire PostgreSQL. Le dessin suivant situe les champs et les actions à rechercher dans la carte moteur.

![Schéma documentaire de la carte moteur PostgreSQL; valeurs fictives, ce n'est pas une capture réelle](images/09-configuration-postgresql.svg)

### 8.1 SQLite — moteur par défaut

SQLite convient aux installations dont les écritures simultanées restent modérées. En multiposte, la base est sur le disque local du PC serveur; les utilisateurs clients ouvrent l'application dans leur navigateur. **Ne partagez jamais le fichier SQLite sur SMB, NAS, clé USB ou dossier synchronisé.**

Pour l'effectif seul, le volume de dossiers élèves n'est pas le principal facteur limitant : ce sont les enregistrements simultanés qui comptent. SQLite permet les lectures concurrentes, mais sérialise les écritures; lors d'un pic, certains enregistrements peuvent attendre ou signaler un conflit. À titre de prudence — et non de seuil garanti ou de résultat de benchmark — visez environ **5 à 10 personnes enregistrant activement au même moment**. Au-delà, surtout vers 20 ou plus, demandez au Super Admin d'évaluer PostgreSQL et de faire un essai de charge.

### 8.2 Passer de SQLite à PostgreSQL — Super Admin uniquement

**À préparer avant d'ouvrir le formulaire :**
1. Installer PostgreSQL sur le PC serveur, démarrer son service et vérifier qu'il accepte les connexions.
2. Créer manuellement dans PostgreSQL une base **vide** et un compte autorisé à créer les tables et à lire/écrire. YelenNotes crée le schéma applicatif, mais ne crée pas la base PostgreSQL.
3. Conserver les identifiants à portée du Super Admin. La saisie doit venir du serveur lui-même ou passer par HTTPS depuis un autre poste. Une connexion PostgreSQL distante doit accepter TLS.

**Dans YelenNotes :**
1. Ouvrir **Administration & Sécurité → Sauvegardes SQLite → Moteur de base de données**.
2. Renseigner l'hôte, le port (souvent `5432`), le nom de la base vide, l'utilisateur et le mot de passe, puis cliquer **Tester PostgreSQL**. Le test valide la connexion réelle et l'authentification.
3. Si le test réussit, ressaisir les paramètres dans le formulaire de migration, taper **MIGRER** et confirmer.
4. YelenNotes crée une sauvegarde SQLite vérifiée, copie les données vers PostgreSQL et contrôle les nombres de lignes et les contraintes. Si une vérification échoue, le basculement est refusé et SQLite reste le moteur actif.
5. Le serveur programme son redémarrage. Si l'écran indique un redémarrage manuel, arrêtez puis relancez proprement l'application. Après reconnexion, vérifiez que **PostgreSQL** est indiqué comme moteur actif.

```mermaid
flowchart LR
    A[SQLite actif] --> B[Test connexion PostgreSQL]
    B -->|échec| A
    B -->|OK et cible vide| C[Sauvegarde SQLite vérifiée]
    C --> D[Copie des données]
    D --> E{Comptages et contraintes OK ?}
    E -->|non| A
    E -->|oui| F[Configuration protégée]
    F --> G[Redémarrage du serveur]
    G --> H[PostgreSQL actif]
    H -. copie SQLite conservée, figée .-> I[Archive de retour aux données antérieures]
```

La base SQLite conservée est un **instantané antérieur** : elle ne reçoit pas les changements faits ensuite dans PostgreSQL. L'interface ne propose pas de retour automatique vers SQLite. Ne changez pas le moteur manuellement et ne restaurez pas une archive SQLite dans PostgreSQL.

### 8.3 Sauvegarder et restaurer selon le moteur actif

- **Sauvegarde manuelle :** cliquez **Lancer la sauvegarde vérifiée**. En mode PostgreSQL, YelenNotes produit une archive logique cohérente dans son propre format; elle ne dépend pas de `pg_dump`.
- **Sauvegardes automatiques :** le réglage de fréquence, de rétention et de dossier s'applique au moteur actif. Vérifiez l'historique après la première échéance.
- **Format :** les archives `.zip` contiennent la base correspondante et les éléments de logos; elles ne sont pas chiffrées au repos par l'application. Gardez-les dans un dossier protégé par ACL/BitLocker.
- **Transport :** utilisez **Export chiffré (USB)** pour obtenir un `.ovb` protégé AES-GCM. La limite actuelle est 520 Mio; choisissez une phrase secrète d'au moins 16 caractères et gardez-la séparément.
- **Restauration :** avant toute restauration, YelenNotes vérifie l'archive et crée une sauvegarde `PRE_RESTORE`. En mode PostgreSQL, importez le `.zip` ou le `.ovb` PostgreSQL, fournissez la phrase secrète si nécessaire et tapez **RESTAURER**. La restauration est contrôlée et réservée au Super Admin.
- **Test isolé (v1.8.43) :** dans **Administration & Sécurité → Sauvegardes SQLite**, l’action **Test isolé** copie et restaure une archive SQLite dans un répertoire temporaire, puis contrôle la copie. Elle ne modifie pas la base active et nettoie l’espace temporaire. Pour PostgreSQL, le résultat signifie uniquement que le snapshot a été inspecté hors connexion : aucune restauration dans un serveur PostgreSQL jetable n’est exécutée. Voir [Test isolé de restauration](FONCTION_TEST_RESTAURATION_ISOLEE_FR.md).
- Une archive PostgreSQL n'est restaurable que dans PostgreSQL avec une révision de schéma compatible; une archive SQLite ne se restaure que dans SQLite. Les exports natifs `pg_dump` ne sont pas le format d'import de cet écran.

Conservez une copie séparée du serveur et vérifiez périodiquement qu'une restauration de test fonctionne. Les bases et archives contiennent des données personnelles; limitez strictement les accès.

## 9. Suivre la validité de la licence

Le nombre de jours restants apparaît en permanence dans la barre supérieure de l'application. Une licence sans date d'expiration est indiquée comme telle. À partir de 15 jours avant l'échéance, un bandeau d'avertissement reste visible dans l'application; le jour d'échéance, il précise que c'est le dernier jour inclus. Si la licence a expiré, l'écran d'activation indique depuis combien de jours. Cet avertissement est affiché dans l'application; il ne s'agit pas d'un courriel ni d'un SMS. Pour renouveler, contactez l'administrateur de votre établissement ou le Super Admin selon votre procédure habituelle.

### Renouvellement par bail signé (si activé par l'administrateur)

Les baux sont facultatifs : ils ne s'activent que si le Super administrateur configure l'installation. Le poste ne doit pas rester connecté en permanence. Avec un bail valide, il peut fonctionner hors ligne jusqu'à l'échéance (30 jours au maximum; la politique peut réduire cette durée). Une révocation ne parvient à un poste isolé qu'à sa prochaine synchronisation ou à l'import d'une réponse signée.

**Option simple sans abonnement (après rotation des clés) :** si aucune autorité HTTPS n'est hébergée, le Super administrateur peut traiter les demandes par échange de fichiers JSON signés, au moyen d'une clé USB. Cela ne demande ni hébergement payant ni connexion Internet sur le poste scolaire. Pour le moment, n'émettez pas de nouveau bail avec l'ancienne clé de signature; suivez l'avis dans [le guide de sécurité des baux](SECURITE_BAUX_LICENCE_HORS_LIGNE_FR.md). Les installations existantes et leurs données restent en place pendant la préparation de la rotation.

Si la section **Renouveler ou importer un bail signé hors ligne** apparaît dans l'écran d'activation :

1. Sur le poste concerné, téléchargez le fichier de demande de bail JSON.
2. Transmettez-le au Super Admin. Pour un site isolé, copiez-le sur USB; l'administrateur le traite dans **Administration → Licences** et renvoie la réponse signée.
3. Sur le même poste, importez cette réponse dans l'écran d'activation. Ne modifiez pas les fichiers JSON et ne réutilisez pas une ancienne réponse : chaque réponse correspond à une demande.

Sans cette section, le renouvellement suit la procédure historique de licence. En cas de refus ou de date incorrecte, l'écran d'activation et la voie de renouvellement restent accessibles; les données scolaires ne sont pas supprimées. Un administrateur déjà authentifié peut accéder aux sauvegardes et exporter une copie chiffrée pendant la récupération.

## 10. Mise à jour et dépannage

La page **Administration & Sécurité → Mises à jour en ligne** permet de vérifier ou d'importer un paquet officiel hors ligne. Faites une sauvegarde vérifiée avant l'opération, ne forcez pas un retour vers une version antérieure et ne fermez pas le serveur avant la fin de l'installation.

Les comptes disposant des permissions d’administration ou d’audit appropriées voient aussi le panneau **Santé du serveur local** sur le tableau de bord. Il résume le mode, le port, la durée d’activité, le statut de licence au démarrage, les sauvegardes automatiques et le dernier diagnostic de démarrage Windows. Le panneau ne signifie pas que le poste est joignable depuis Internet : il confirme seulement que l’application répond localement lorsqu’on consulte le tableau de bord. Le statut du raccourci et son journal concernent la session Windows qui exécute le serveur.

Le lien **Assistant de reprise** lance des contrôles en lecture seule de la base active et de la dernière sauvegarde enregistrée, puis propose des vérifications prudentes. Il ne crée pas de sauvegarde, ne restaure pas de fichier et ne redémarre pas le serveur. Consultez [Assistant de reprise après incident](FONCTION_ASSISTANT_REPRISE_INCIDENT_FR.md); avant toute intervention, protégez une copie des données et demandez l’accord de l’administrateur responsable.

![Écran de mise à jour d'OviCloud Notes](images/08-mises-a-jour.png)

| Symptôme | Vérification / action |
|---|---|
| La page ne s'ouvre pas | Vérifiez que l'application tourne sur le serveur; en multiposte, contrôlez l'adresse IP et la connexion au même réseau local. |
| Connexion refusée | Faites vérifier l'activation du compte et le mot de passe par l'administrateur; évitez les essais répétés. |
| Élève ou note introuvable | Confirmez l'année, la classe, la période, les filtres et vos permissions. |
| Résultat incomplet ou non classé | Contrôlez les cellules vides, les absences/dispenses et la configuration des matières. |
| L'application ne démarre plus après une panne | Ne manipulez pas directement les fichiers de base; prévenez le Super Admin pour contrôler le moteur actif, l'intégrité et les journaux, puis restaurer une archive du même moteur si nécessaire. |

Pour les procédures détaillées de restauration, récupération d'accès et mise à jour, consultez [Procédure de sauvegarde, restauration et mise à jour](PROCEDURE_SAUVEGARDE_MISE_A_JOUR_FR.md) et [Guide d'installation et de déploiement](GUIDE_INSTALLATION_DEPLOIEMENT_FR.md).

---

**Fin du guide utilisateur · OviCloud Notes v1.8.66**
