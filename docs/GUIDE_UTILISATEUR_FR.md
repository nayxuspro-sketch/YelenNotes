<p align="center"><img src="../resources/static/images/ovicloud-logo.png" alt="Logo OviCloud" width="160"></p>

# Guide utilisateur — OviCloud Notes v1.5.0

**Édition française · Écoles primaires · Burkina Faso**

**Public :** direction, administration, enseignants et autres comptes autorisés.

**Fonctionnement :** application web locale, utilisable sans Internet sur un poste seul ou sur le réseau local de l'école.

> **À propos des captures.** Les écrans de ce guide proviennent de l'application OviCloud Notes v1.5.0, exécutée en mode démonstration. Tous les noms d'élèves, établissement, notes, chiffres et comptes visibles sont fictifs. Le bandeau « MODE DÉMONSTRATION » confirme l'isolation de la base de démonstration. Ne vous servez pas des identifiants de démonstration sur une installation réelle.

## 1. Découvrir et ouvrir une session

Lancez l'application sur l'ordinateur serveur, puis ouvrez dans votre navigateur l'adresse indiquée au démarrage. En monoposte, il s'agit généralement de `http://127.0.0.1:5000`. En réseau local, utilisez l'adresse IP du serveur, par exemple `http://192.168.1.10:5000`.

![Connexion à OviCloud Notes — écran de démonstration](images/01-connexion.png)

Connectez-vous avec l'identifiant et le mot de passe individuels fournis par l'administrateur. Vérifiez l'adresse et l'identité de l'utilisateur avant de saisir des données. Le compte démo affiché dans cette capture est réservé aux essais sur la base fictive.

Après connexion, le tableau de bord présente l'école et l'année sélectionnée, l'effectif, les classes, l'équipe enseignante, les indicateurs de résultats et des raccourcis vers les tâches fréquentes.

![Tableau de bord OviCloud Notes — données fictives](images/02-tableau-de-bord.png)

La navigation latérale donne accès aux années et périodes, aux élèves, à l'organisation pédagogique, aux évaluations, aux résultats, aux finances et aux outils d'administration. Les menus et les actions visibles dépendent des permissions de votre compte. Le sélecteur d'année en haut de page permet de travailler sur l'année active souhaitée.

## 2. Préparer l'année et l'établissement

Lors de la première utilisation d'une base vierge, créez ou vérifiez d'abord l'année scolaire et les périodes d'évaluation, puis les classes, les matières et les coefficients. Complétez les coordonnées et le logo de l'établissement. Les noms de titulaires et de direction associés aux documents doivent être vérifiés avant l'édition.

Ordre de préparation recommandé :
1. **Établissement & Logo** : nom officiel, localité, CEB, contacts et logo.
2. **Années & Périodes** : année scolaire, date de référence de calcul de l'âge, trimestres/périodes et leur état.
3. **Classes & Titulaires** : classes, niveau, titulaires et direction.
4. **Matières & Barèmes** : disciplines, notes maximales et coefficients.
5. **Barèmes & Appréciations** : échelle de calcul, arrondi, règles d'absences/dispenses et libellés d'appréciation.
6. **Élèves & Inscriptions** : saisie individuelle ou import du modèle Excel fourni.

Une installation neuve peut proposer un assistant de première mise en service. Créez un mot de passe robuste et conservez-le dans un endroit sûr. Ne réutilisez pas un compte partagé entre plusieurs employés.

## 3. Comptes et permissions

Le Super administrateur/administre les paramètres globaux; le Directeur pilote l'établissement et les décisions pédagogiques; le Secrétaire gère notamment les inscriptions; l'Enseignant travaille sur les classes qui lui sont attribuées; le Comptable intervient dans les fonctions financières; le Surveillant suit les absences et la discipline; un compte Consultation ne dispose que des accès explicitement autorisés. Les rôles détaillés sont définis dans **Administration & Sécurité → Rôles & Permissions**. Les droits peuvent être personnalisés : respectez les règles de l'établissement et accordez uniquement les accès nécessaires.

Pour créer ou modifier un utilisateur, ouvrez **Administration & Sécurité → Comptes utilisateurs** (si vous en avez le droit), attribuez un identifiant unique, un rôle approprié et, lorsque requis, les classes ou établissements autorisés. Les nouveaux mots de passe doivent comporter au moins **12 caractères** (maximum 128); une phrase de passe est recommandée. Chaque personne doit conserver son compte; déconnectez-vous lorsque vous quittez le poste. En cas de perte de mot de passe, contactez l'administrateur de l'établissement.

## 4. Gérer les élèves

Ouvrez **Gestion des élèves → Élèves & Inscriptions**. Sélectionnez l'année et la classe avant de rechercher ou d'ajouter un dossier.

![Liste des élèves fictifs — gestion des inscriptions](images/03-eleves-inscriptions.png)

Vous pouvez rechercher par nom, prénom ou matricule, filtrer les élèves, ouvrir un dossier ou créer une inscription. Pour une importation, téléchargez le modèle Excel depuis la page, respectez ses en-têtes et formats, puis utilisez **Importer Excel (.xlsx)**. Relisez le bilan d'importation et corrigez les lignes signalées avant de poursuivre. Contrôlez en particulier les dates de naissance, le sexe, la classe et les doublons.

Si un élève quitte l'école, utilisez la fonction de désactivation prévue plutôt que de supprimer son historique pédagogique. Les procédures de passage d'année et de redoublement sont accessibles depuis le module élèves : vérifiez chaque décision avant validation.

## 5. Saisir les notes

Ouvrez **Évaluations et notes → Saisie des notes**, puis choisissez la classe, la période (elle doit être ouverte) et, si besoin, la matière. Les colonnes affichées dépendent de la matrice pédagogique de la classe.

![Grille de saisie des notes — classe fictive](images/04-saisie-des-notes.png)

- Entrez une valeur dans le barème indiqué pour la matière; le zéro numérique est une note réelle.
- `ABS` indique une absence, et `DISP` une dispense lorsque cette option est autorisée.
- Une cellule vide signifie **non saisie**, pas zéro. Elle peut rendre le dossier incomplet et l'élève non classé.
- Les raccourcis clavier indiqués au-dessus de la grille accélèrent la saisie; les flèches et Tab déplacent le curseur selon l'indication affichée.
- La page indique l'état d'enregistrement. Vérifiez cet indicateur et utilisez **Enregistrer toutes les notes** si nécessaire avant de quitter.

Saisissez uniquement les résultats vérifiés. Après la saisie, contrôlez les notes manquantes, les valeurs hors barème et les moyennes provisoires. L'historique des saisies aide à auditer les modifications.

## 6. Bulletins, relevés et décisions annuelles

Dans **Bulletins et résultats → Bulletins scolaires PDF**, sélectionnez la classe, le type de bulletin (périodique ou annuel), la période et éventuellement un élève. Contrôlez l'aperçu avant impression, puis générez le PDF individuel, pour une sélection ou pour toute la classe.

![Aperçu de bulletin scolaire fictif](images/05-bulletins-pdf.png)

Les **Relevés de notes**, le **Classement de mérite** et le **Tableau synoptique** proposent les synthèses correspondant aux filtres choisis. Vérifiez l'année, la période, la classe, les effectifs et les matières avant tout export PDF ou Excel. Les résultats incomplets ne doivent pas être interprétés comme des décisions définitives.

Dans un build qui intègre les bulletins vérifiables, chaque page de bulletin comporte un QR signé. Le Super Admin peut exporter la clé publique à remettre à la CEB par un canal de confiance et ouvrir le vérificateur hors ligne. Consultez [Bulletins vérifiables hors ligne](FONCTION_BULLETIN_VERIFIABLE_FR.md) avant de diffuser ces PDF.

La **Proposition de fin d'année** récapitule les résultats annuels et peut afficher des propositions automatiques. Elles sont des aides à la décision pédagogique : l'autorité compétente doit examiner et valider les décisions définitives avant leur diffusion ou le passage d'année.

![Proposition annuelle — classe et élèves fictifs](images/06-proposition-fin-annee.png)

## 7. Communication familiale par SMS — file locale et SMSGate

La page **Espace Parent / Tuteur** permet à chaque parent de choisir les avis qu'il souhaite recevoir : bulletin disponible et/ou absence. Un personnel autorisé peut consigner hors ligne le choix recueilli auprès de la famille dans **Administration & Sécurité → Communication familles**. Le consentement est désactivé par défaut; le numéro doit être saisi au format international.

Les événements créent des aperçus dans la file locale. L'envoi utilise SMSGate Local Server sur Android, après vérification de disponibilité et confirmation manuelle de chaque message. L'absence ne contient que le prénom et la date; le message de résultats annonce uniquement que le bulletin est disponible. Aucun chiffre ou appréciation n'est transmis. L'utilisateur confirme que sa configuration PC–téléphone a envoyé un SMS réel, qui a été reçu. Cette validation concerne le montage essayé et ne garantit pas d'autres appareils, SIM, opérateurs ou modes de liaison. Consultez [Communication familiale adaptée au faible réseau](FONCTION_COMMUNICATION_FAMILLES_FAIBLE_RESEAU_FR.md) pour les étapes, les précautions HTTP et les limites.

## 8. Sauvegarder et protéger les données

Ouvrez **Administration & Sécurité → Sauvegardes SQLite**. L'écran affiche l'intégrité de la base, la politique automatique et l'historique. Une sauvegarde manuelle peut être créée avec un libellé et téléchargée pour être copiée sur un support externe sécurisé.

![Sauvegarde et restauration — base de démonstration](images/07-sauvegardes.png)

Bonnes pratiques :
- Effectuez une sauvegarde avant les clôtures, les changements importants et les mises à jour; vérifiez qu'elle est bien téléchargée.
- Les sauvegardes conservées sur le serveur sont des ZIP non chiffrés par l'application : protégez leur volume avec BitLocker et des ACL. Pour un transfert, utilisez **Exporter chiffré (USB)** : l'application produit un fichier `.ovb` authentifié AES-GCM. Choisissez une phrase secrète d'au moins 16 caractères et conservez-la séparément; si elle est perdue, l'archive ne pourra pas être restaurée. Un dossier de sauvegarde directement placé sur un support externe doit être sur un volume BitLocker.
- Gardez au moins une copie déconnectée du serveur, dans un lieu sûr, avec accès limité aux personnes autorisées.
- Une restauration remplace l'état actuel : elle est réservée à un administrateur. Vérifiez l'archive et suivez la confirmation demandée à l'écran; ne restaurez pas pour un simple essai.
- Ne partagez jamais la base SQLite sur un dossier réseau. Les postes clients accèdent à l'application par le navigateur et le serveur local.
- Protégez les données personnelles des élèves conformément aux règles de l'établissement; ne transmettez pas les exports à des personnes non autorisées.

## 9. Suivre la validité de la licence

Le nombre de jours restants apparaît en permanence dans la barre supérieure de l'application. Une licence sans date d'expiration est indiquée comme telle. À partir de 15 jours avant l'échéance, un bandeau d'avertissement reste visible dans l'application; le jour d'échéance, il précise que c'est le dernier jour inclus. Si la licence a expiré, l'écran d'activation indique depuis combien de jours. Cet avertissement est affiché dans l'application; il ne s'agit pas d'un courriel ni d'un SMS. Pour renouveler, contactez l'administrateur de votre établissement ou le Super Admin selon votre procédure habituelle.

## 10. Mise à jour et dépannage

La page **Administration & Sécurité → Mises à jour en ligne** permet de vérifier ou d'importer un paquet officiel hors ligne. Faites une sauvegarde vérifiée avant l'opération, ne forcez pas un retour vers une version antérieure et ne fermez pas le serveur avant la fin de l'installation.

![Écran de mise à jour d'OviCloud Notes](images/08-mises-a-jour.png)

| Symptôme | Vérification / action |
|---|---|
| La page ne s'ouvre pas | Vérifiez que l'application tourne sur le serveur; en multiposte, contrôlez l'adresse IP et la connexion au même réseau local. |
| Connexion refusée | Faites vérifier l'activation du compte et le mot de passe par l'administrateur; évitez les essais répétés. |
| Élève ou note introuvable | Confirmez l'année, la classe, la période, les filtres et vos permissions. |
| Résultat incomplet ou non classé | Contrôlez les cellules vides, les absences/dispenses et la configuration des matières. |
| L'application ne démarre plus après une panne | Ne manipulez pas directement le fichier SQLite; prévenez l'administrateur pour vérifier l'intégrité et les journaux, puis restaurer une sauvegarde vérifiée si nécessaire. |

Pour les procédures détaillées de restauration, récupération d'accès et mise à jour, consultez [Procédure de sauvegarde, restauration et mise à jour](PROCEDURE_SAUVEGARDE_MISE_A_JOUR_FR.md) et [Guide d'installation et de déploiement](GUIDE_INSTALLATION_DEPLOIEMENT_FR.md).

---

**Fin du guide utilisateur · OviCloud Notes v1.5.0**
