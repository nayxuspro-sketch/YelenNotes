================================================================================
OVICLOUD NOTES — Application locale de gestion et de calcul des notes scolaires
Écoles primaires du Burkina Faso — Version 1.8.45
================================================================================
Nom commercial mis à jour vers OviCloud Notes. Les noms techniques historiques YelenNotes.exe,
YELEN-NOTES et les chemins de données sont conservés pour protéger les licences et installations existantes.
La version v1.8.45 ajoute le passeport scolaire sécurisé pour un transfert hors ligne entre établissements, tous cycles configurés confondus. Le paquet signé et chiffré ne contient que l’identité minimale, les inscriptions et les résultats des années clôturées. L’établissement d’accueil vérifie l’empreinte transmise séparément, examine le parcours puis accepte manuellement; l’historique reste en lecture seule. Le dossier source n’est pas supprimé. La version v1.8.44 avait amélioré la zone manuscrite des bulletins du post-primaire et du secondaire. Lorsque l’asset Windows signé `ovicloud-update-v1.8.45.zip` sera disponible dans la release officielle, vérifiez sa signature dans l’application avant l’installation. Il s’agit d’une mise à jour d’une installation existante compatible, pas d’un installeur vierge. Pour un nouveau poste client, demandez le dossier portable complet ou le Kit Client École au Super administrateur. Consultez `docs/FONCTION_PASSEPORT_SCOLAIRE_FR.md` avant tout transfert; pour la rotation compatible des clés de licence, suivez `docs/PROCEDURE_ROTATION_CLE_LICENCE_FR.md`.


FONCTIONNEMENT HORS LIGNE (WINDOWS 10 / WINDOWS 11 — 64 BITS)
Pour le dossier portable compilé, aucune connexion Internet ni installation de Python n’est requise sur le poste client. Le Kit Client source peut nécessiter Python et Internet lors de son premier démarrage sur le poste client.


DÉPLOIEMENT ET ACTIVATION D’UN POSTE CLIENT ÉCOLE
- Le Super administrateur peut fournir soit le dossier Windows compilé `dist/YELEN-NOTES/`, soit le Kit Client École ZIP. Le kit ne contient pas la clé privée du Super administrateur.
- Pour le dossier compilé, copiez le dossier entier sur le disque local fixe du poste client; ne copiez pas seulement `YelenNotes.exe`.
- Au premier démarrage, relevez l’empreinte matérielle affichée et transmettez-la au Super administrateur. Importez ensuite la licence `.ylic` émise pour ce poste.
- La licence est liée à l’ordinateur : ne déplacez pas le dossier client après activation. Pour un poste qui accède à un serveur multiposte déjà installé, utilisez seulement le navigateur et l’adresse du serveur; n’installez pas une seconde copie de l’application.
- N’utilisez jamais un paquet client pour remplacer ou réinstaller l’installation Super Admin.

1. DÉMARRAGE EN MODE MONOPOSTE (UN SEUL ORDINATEUR)
   - Pour la première installation, double-cliquez sur "Lancer_Monoposte.bat"
     (ou "Lancer_Monoposte.vbs") : ce lanceur configure l'autodémarrage Windows.
   - Votre navigateur s'ouvre automatiquement sur : http://127.0.0.1:5000
   - Lors du premier lancement par le lanceur, OviCloud Notes ajoute un raccourci
     au démarrage de la session Windows de l'utilisateur courant (sur disque fixe).
     Aux connexions suivantes, le serveur démarre silencieusement sans ouvrir le navigateur.
   - Ouvrez ensuite http://127.0.0.1:5000/ dans votre navigateur.
   - Pour retirer l'autodémarrage, lancez "Desactiver_Demarrage_Automatique.vbs".
     "Arreter_Yelen_Notes.vbs" arrête seulement le serveur jusqu'à la prochaine connexion.

2. DÉMARRAGE EN MODE MULTIPOSTE (RÉSEAU LOCAL WI-FI OU ETHERNET)
   - Sur l'ordinateur serveur de l'école uniquement :
     a) Exécutez une première fois "Autoriser_PareFeu_Reseau_Prive.bat"
        (clic droit -> Exécuter en tant qu'administrateur).
     b) Lancez "Lancer_Multiposte_Reseau.bat" depuis un disque local fixe.
        Le lanceur configure le démarrage Multiposte à chaque ouverture de
        session de l'utilisateur courant, sans ouvrir le navigateur.
   - La fenêtre affiche l'adresse IP locale du serveur (ex. http://192.168.1.10:5000).
     Après chaque connexion Windows, ouvrez cette adresse dans le navigateur.
   - Sur les autres postes de l'école, ouvrez simplement le navigateur et tapez
     cette adresse. N'installez rien sur les postes clients et ne partagez jamais
     directement le fichier ecole.db sur le réseau.
   - Le raccourci Windows est unique : le dernier lanceur (Monoposte ou
     Multiposte) utilisé détermine le mode qui démarrera à la prochaine session.

3. EMPLACEMENT DES DONNÉES SCOLAIRES (SÉPARÉES DU PROGRAMME)
   - Par défaut : C:\ProgramData\YelenNotes\ (ou %LOCALAPPDATA%\YelenNotes\)
   - Remplacer le dossier YELEN-NOTES lors d'une mise à jour ne supprime jamais
     vos données scolaires.
   - Effectuez régulièrement des sauvegardes via "Administration & Sécurité"
     puis "Sauvegardes SQLite". Pour le transport USB, utilisez l'export chiffré.

4. BASE DE DÉMONSTRATION SÉPARÉE
   - Pour découvrir le logiciel avec des données fictives sans toucher à la base
     réelle de l'école, lancez "Lancer_Demonstration.bat".

5. RÉCUPÉRATION DU MOT DE PASSE ADMINISTRATEUR SUR LE SERVEUR
   - Ouvrez une invite de commandes dans ce dossier et exécutez :
     YelenNotes.exe --reset-admin admin

6. NAVIGATION ET FONCTIONS PÉDAGOGIQUES
   - Pour les comptes avec les permissions d'administration ou d'audit appropriées, le tableau
     de bord présente le panneau « Santé du serveur local » : mode, port, durée d'activité,
     statut de licence au démarrage, sauvegardes et diagnostic de l'autodémarrage Windows.
     Il confirme la réponse locale de l'application, pas l'accessibilité depuis Internet.
   - Le menu latéral affiche la marque OviCloud et les rubriques accordées à votre compte.
     Sur ordinateur, le bouton de la barre supérieure réduit ou développe le menu;
     sur mobile, le bouton menu ouvre un panneau latéral.
   - Dans la matrice RBAC, les intitulés des colonnes restent visibles pendant le défilement
     vertical et la colonne des modules reste figée lors du défilement horizontal.
   - La permission « Fiches vierges » permet de dissocier l'impression d'une fiche vierge
     de la saisie des notes; l'accès est contrôlé au bouton et sur le serveur.
   - Le Directeur peut vérifier et installer les mises à jour signées si la licence active
     et ses permissions le permettent; consultation et installation sont des droits distincts.
   - L'Assistant de remédiation est réservé à une licence Multiposte Réseau et fournit
     des repères explicites, des pistes, une fiche imprimable et un simulateur hypothétique;
     la simulation n'est pas une prédiction et ne modifie aucune note.
   - Le résumé vocal du bulletin peut inclure un court message parlé par l’enseignant;
     le navigateur assemble le WAV et n’envoie ni n’archive l’enregistrement.
   - Pour les évaluations papier par photo, vérifiez et confirmez vous-même chaque lecture
     avant l'enregistrement : aucune note n'est sauvegardée par la reconnaissance seule.
   - Le passeport scolaire exporte un dossier minimal chiffré et signé pour un autre
     établissement. Transmettez fichier, phrase secrète et empreinte par des canaux distincts;
     l’école d’accueil doit vérifier l’identité, examiner le dossier et accepter l’import.
     Les résultats importés restent archivés en lecture seule et ne modifient pas les moyennes.
   - Le Super administrateur peut suspendre temporairement un établissement avec un motif
     et une date de fin depuis Rôles & Permissions. Les nouvelles connexions sont refusées,
     les sessions concernées sont fermées à leur prochaine requête et la suspension expire
     automatiquement; les autres périmètres autorisés des comptes multi-établissements restent accessibles.

Consultez docs/GUIDES_OVICLOUD_FR.md pour l'index des guides d'utilisation,
d'installation, des fonctions et de la maintenance. Les baux de licence sont facultatifs :
aucune connexion permanente n'est requise et l'autorité HTTPS n'est pas hébergée par la release.
La clé privée historique suivie dans le dépôt public est compromise : ne l'utilisez jamais pour
signer de nouvelles licences ou de nouveaux baux. Suivez `docs/PROCEDURE_ROTATION_CLE_LICENCE_FR.md`
et migrez les postes clients concernés avant de reprendre les émissions. Préservez les installations
et les données existantes. Consultez `docs/HEBERGEMENT_AUTORITE_LICENCE_SANS_FRAIS_FR.md` avant
toute exposition publique. Les PDF v1.8.2 sont des archives; les sources Markdown à jour sont dans
Le guide du passeport scolaire et les autres sources Markdown se trouvent dans `docs/` et dans
`docs/downloads/OviCloud_Guides_v1.8.45_FR.zip`. La version installable doit être obtenue depuis la
release officielle et son asset Windows signé.
================================================================================
