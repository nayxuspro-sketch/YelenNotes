# Guide d'installation et de déploiement — OviCloud Notes v1.8.68

<table>
  <tr>
    <td width="62" valign="middle"><img src="../resources/static/images/ovicloud-mark.png" alt="" width="48"></td>
    <td valign="middle"><strong>OVICLOUD NOTES</strong><br><sub>INSTALLATION & DÉPLOIEMENT · FRANÇAIS</sub></td>
    <td align="right" valign="middle"><a href="GUIDES_OVICLOUD_FR.md">Tous les guides</a></td>
  </tr>
</table>

---

## Sommaire

- [1. Choisir le déploiement](#1-choisir-le-déploiement)
- [2. Installation Windows à partir du paquet portable](#2-installation-windows-à-partir-du-paquet-portable)
- [3. Déployer en mode monoposte](#3-déployer-en-mode-monoposte)
- [4. Déployer en multiposte sur le réseau local](#4-déployer-en-multiposte-sur-le-réseau-local)
- [5. Installation depuis le code source (Windows)](#5-installation-depuis-le-code-source-windows)
- [6. Première configuration de l'établissement](#6-première-configuration-de-létablissement)
- [7. Vérification de fonctionnement et diagnostic](#7-vérification-de-fonctionnement-et-diagnostic)
- [8. Sauvegardes, mises à jour, arrêt et reprise](#8-sauvegardes-mises-à-jour-arrêt-et-reprise)

> Guide de déploiement OviCloud Notes v1.8.68. Lorsque la release v1.8.68 sera publiée après réussite du build et de la signature protégés, l’asset `ovicloud-update-v1.8.68.zip` sera réservé à la mise à jour d’une installation existante compatible, pas à une nouvelle installation. Faites une sauvegarde vérifiée et contrôlez la signature dans l’application avant l’application. Pour une nouvelle école cliente, suivez la procédure de création du dossier portable ou du Kit Client ci-dessous; n’utilisez que des sources validées.

**Édition française · Windows 10/11 64 bits · Monoposte et réseau local multiposte**

**Application locale hors ligne** : Internet n'est pas requis pour l'usage quotidien. Le LAN relie les postes au serveur; ce n'est pas un accès Internet. SQLite reste le choix par défaut; PostgreSQL est une option pour un serveur déjà équipé et géré par l'école.

> **Captures et schémas :** les captures PNG montrent des données fictives issues du mode démonstration. Le visuel PostgreSQL est une illustration documentaire de la carte de configuration, pas une capture d'une installation connectée.

> **Compatibilité historique :** le nom commercial est OviCloud Notes. Pour ne pas casser les installations et scripts existants, les exécutables, chemins, base de données, répertoires et identifiants techniques historiques (notamment `YelenNotes.exe`, `YELEN-NOTES`, `YelenNotes`, `ecole.db`, `config/yelen_notes.ini`) sont conservés.

## 1. Choisir le déploiement

- **Monoposte** : un ordinateur exécute l'application et l'utilise dans son navigateur.
- **Multiposte LAN** : un poste serveur exécute l'application et héberge la base; les autres ordinateurs se connectent au serveur depuis leur navigateur, sur le même réseau local.
- **Démonstration** : base fictive isolée réservée à la formation et aux essais; ne jamais y saisir les dossiers réels de l'école.
- **Moteur de données** : SQLite par défaut pour une exploitation locale avec peu d'écritures concurrentes; PostgreSQL conseillé lorsque plusieurs utilisateurs enregistrent souvent au même moment. Le nombre d'élèves seul ne détermine pas le choix.

En multiposte, utilisez un ordinateur fiable, un SSD si possible, une alimentation protégée et une adresse IP stable. Ne lancez pas plusieurs instances de production sur la même base.

## 2. Installation Windows à partir du paquet portable

La distribution Windows produite par PyInstaller est un dossier autonome; Python et Docker ne sont pas requis sur le poste de destination.

1. Pour une première installation dédiée à une école cliente, demandez au Super administrateur le dossier complet `dist/YELEN-NOTES/` compilé depuis une source validée. L'asset signé `ovicloud-update-v1.8.68.zip`, lorsqu'il sera publié, sera réservé à la mise à jour d'une installation existante compatible; ne l'utilisez pas comme installeur vierge.
2. Extrayez le dossier complet, sans supprimer ni renommer ses éléments. Par exemple : `C:\Applications\YELEN-NOTES\`.
3. Vérifiez que les répertoires de ressources et les fichiers d'exécution sont présents; n'exécutez pas le programme depuis l'intérieur de l'archive ZIP.
4. Pour une utilisation monoposte, lancez le raccourci ou le script **Lancer_Monoposte.bat** inclus dans le paquet. Au premier démarrage, autorisez l'initialisation de la base et créez/configurez les comptes de l'établissement.
5. Ouvrez dans le navigateur l'adresse locale communiquée par l'application, généralement `http://127.0.0.1:5000`.

Le paquet portable généré place les lanceurs Windows à la racine du dossier (`Lancer_Monoposte.bat`, `Lancer_Multiposte_Reseau.bat` et `Lancer_Demonstration.bat`), ainsi que les scripts auxiliaires. Dans le dépôt source, ils se trouvent sous `packaging\`. Consultez le `README.txt` livré avec la version téléchargée.

### Emplacements des données

Le dossier du programme et les données métier sont séparés. Sous Windows, le répertoire de données par défaut est `C:\ProgramData\YelenNotes\` si cet emplacement est accessible en écriture; sinon l'application utilise `%LOCALAPPDATA%\YelenNotes\`. En mode SQLite, la base locale est `database\ecole.db`; en mode PostgreSQL, les données résident dans le cluster géré par le service PostgreSQL et les paramètres de connexion chiffrés sont conservés dans le dossier de données YelenNotes. Les archives, documents, logos et journaux restent dans les dossiers applicatifs. Confirmez le moteur actif et les chemins effectifs avant d'organiser les sauvegardes. La clé Ed25519 du passeport scolaire se trouve dans le sous-dossier `keys/` du dossier de données de l’établissement source. Une mise à jour normale doit conserver ce dossier. Sauvegardez-le séparément sous contrôle d’accès; les sauvegardes de base seules ne garantissent pas sa conservation. Ne copiez jamais la clé privée sur les postes destinataires. Sa perte entraîne une nouvelle empreinte pour les prochains passeports, qu’il faudra communiquer aux établissements destinataires par un canal de confiance.

**Ne supprimez, ne déplacez et ne synchronisez pas une base active pendant que le service tourne.** Le fichier SQLite doit rester sur le disque local du serveur; n'ouvrez jamais le cluster PostgreSQL à partir d'un partage de fichiers. Pour la sauvegarde et la restauration, utilisez les fonctions intégrées et la procédure dédiée.

## 3. Déployer en mode monoposte

1. Installez le dossier portable sur le disque local, dans un emplacement où le compte exploitant a les droits nécessaires.
2. Lancez **Lancer_Monoposte.bat** (ou **Lancer_Monoposte.vbs**) pour configurer l'autodémarrage. Si vous lancez directement `YelenNotes.exe`, le raccourci automatique ne sera pas installé.
3. Lors de ce premier lancement depuis un disque local fixe, le lanceur ajoute un raccourci **OviCloud Notes** au démarrage de la session Windows de l'utilisateur courant (sans privilèges administrateur). Le démarrage automatique est déclenché après l'ouverture de session (pas avant l'écran de connexion) et attend 10 secondes pour laisser Windows terminer l'initialisation. Le serveur redémarrera ensuite silencieusement à chaque ouverture de session, sans ouvrir automatiquement le navigateur. En cas d'échec du lanceur, consultez `%LOCALAPPDATA%\YelenNotes\logs\autostart.log`; pour une erreur d’initialisation serveur, consultez `C:\ProgramData\YelenNotes\logs\application.log`.
4. Ouvrez `http://127.0.0.1:5000/` dans le navigateur et connectez-vous en tant qu'administrateur d'établissement.
5. Terminez l'assistant de configuration : établissement, année/périodes, classes, matières/barèmes, utilisateurs et élèves.
6. Pour désactiver l'autodémarrage, lancez **Desactiver_Demarrage_Automatique.vbs** depuis le dossier du programme ou supprimez le raccourci OviCloud Notes du dossier Démarrage de Windows. **Arreter_Yelen_Notes.vbs** arrête seulement le serveur pour la session en cours; le prochain démarrage de Windows le relancera.
7. Ne débranchez pas le poste et ne coupez pas l'alimentation pendant une écriture ou une sauvegarde.

![Capture du tableau de bord en mode démonstration — données fictives](images/02-tableau-de-bord.png)

*Repère visuel de l'interface après connexion; les données visibles sont fictives.*

## 4. Déployer en multiposte sur le réseau local

### 4.1 Poste serveur

1. Extrayez la distribution complète sur le poste serveur. Il héberge la seule instance de production; avec SQLite, la base est un fichier local, et avec PostgreSQL le serveur YelenNotes se connecte au service PostgreSQL configuré.
2. Reliez le serveur au routeur/switch de l'école, de préférence en Ethernet. Configurez le réseau Windows comme réseau privé et, si possible, réservez une adresse IP stable, par exemple `192.168.1.10`.
3. Si nécessaire, exécutez **Autoriser_PareFeu_Reseau_Prive.bat** en tant qu'administrateur Windows. Autorisez seulement le réseau privé et le port de l'application; ne publiez pas le service sur Internet. Cette règle de pare-feu n'est pas créée par le lanceur.
4. Lancez **Lancer_Multiposte_Reseau.bat** depuis le disque local fixe du serveur. Le lanceur ajoute/remplace le raccourci unique **OviCloud Notes** dans le dossier Démarrage de l'utilisateur courant; à chaque ouverture de session, le serveur Multiposte démarrera en arrière-plan sans ouvrir le navigateur.
5. Vérifiez l'adresse LAN affichée, par exemple `http://192.168.1.10:5000`, puis utilisez-la depuis les postes clients. Le raccourci ne démarre le serveur qu'après connexion à Windows; le poste doit rester allumé et connecté au LAN pendant l'utilisation.
6. Le raccourci Démarrage est partagé entre les modes : le dernier lanceur (Monoposte ou Multiposte) utilisé choisit le mode de la prochaine session. N'exécutez le lanceur Multiposte que sur le poste serveur de l'école.

### 4.2 Postes clients

Sur chaque ordinateur client, connectez-vous au même réseau local puis ouvrez un navigateur à l'adresse du serveur, par exemple `http://192.168.1.10:5000`. Aucun programme ni base locale ne doit être installé sur les clients. Attribuez à chaque membre du personnel un compte individuel avec les permissions et classes adaptées.

### 4.3 Règles indispensables de stockage et d'accès

- En mode SQLite, le fichier `ecole.db` doit rester sur le disque local du poste qui exécute le serveur.
- **Ne placez jamais un fichier SQLite actif sur un partage Windows/SMB, NAS, clé USB, OneDrive ou autre dossier synchronisé.** En mode PostgreSQL, n'exposez pas les fichiers du cluster : seul le service PostgreSQL doit les gérer.
- Les navigateurs clients se connectent au serveur web YelenNotes; ils ne se connectent jamais directement au fichier SQLite ni au port PostgreSQL.
- Ne redirigez pas le port 5000 sur le routeur vers Internet. L'application est destinée au réseau privé local.
- Le pare-feu ne doit autoriser que les connexions nécessaires depuis le LAN privé; sécurisez également le Wi-Fi par un mot de passe robuste.
- Maintenez les comptes individuels, mots de passe confidentiels et sauvegardes hors du poste serveur sous contrôle.

#### Schéma d'accès aux données

```mermaid
flowchart LR
    U[Postes clients : navigateur] -->|HTTP local ou HTTPS via proxy| W[Serveur YelenNotes : Waitress + Flask]
    W --> S[SQLAlchemy + pilote actif]
    S -->|choix par défaut| Q[SQLite : fichier local au serveur]
    S -->|option réseau TLS| P[Service PostgreSQL : serveur ou hôte local]
    U -. aucun accès direct .-> Q
    U -. aucun accès direct au port DB .-> P
```

### 4.4 Chiffrement HTTPS du réseau local (configuration avancée)

Waitress sert l'application en HTTP; le mode multiposte standard ne chiffre donc pas le trafic entre le navigateur et le serveur. Pour protéger les identifiants et les données sur un LAN partagé, placez un reverse proxy TLS administré par l'école devant Waitress, avec un certificat de confiance installé sur les postes clients. Le proxy doit remplacer (et non relayer) les en-têtes `X-Forwarded-For`, `X-Forwarded-Proto` et `X-Forwarded-Host`.

Dans `config\\yelen_notes.ini`, ajoutez sous `[security]` :

```ini
trusted_proxy_hops = 1
```

Ne réglez cette valeur à `1` que si **un seul proxy approuvé** se trouve devant l'application. La valeur `0` par défaut ignore les en-têtes transférés non fiables. Restreignez par pare-feu le port Waitress aux connexions provenant du proxy; sinon un client LAN pourrait joindre Waitress directement en falsifiant ces en-têtes. N'exposez ni le proxy ni Waitress sur Internet. Avec HTTPS reconnu, l'application ajoute `Secure` au cookie de session, conserve `SameSite=Lax` et envoie HSTS.

Cette configuration ne fournit ni certificat ni reverse proxy : leur installation, renouvellement et sauvegarde relèvent de l'administrateur réseau. Testez-la sur un réseau pilote avant le déploiement général. Le monoposte local peut continuer à utiliser HTTP sur `127.0.0.1`.

### 4.5 Option PostgreSQL — préparation, migration et exploitation

PostgreSQL est facultatif; YelenNotes ne l'installe ni ne démarre le service. Il est destiné aux écoles qui ont un administrateur capable de gérer le moteur et ses sauvegardes. La cible doit être une base dédiée, vide, créée au préalable.

![Schéma documentaire de la carte PostgreSQL; valeurs d'exemple, pas une capture de serveur actif](images/09-configuration-postgresql.svg)

**Préparer le serveur de base :**
1. Installer une version PostgreSQL compatible avec le système et la politique de l'école, puis démarrer le service. Il n'y a pas de détection fiable basée seulement sur la présence d'un exécutable : le bouton de test YelenNotes valide la connexion réelle.
2. Créer une base vide et un rôle applicatif avec les droits nécessaires pour créer le schéma/tables puis lire et écrire les données. YelenNotes ne crée pas la base elle-même.
3. Si PostgreSQL est sur un autre hôte, limiter le pare-feu au serveur YelenNotes et activer TLS. Le pilote YelenNotes impose `sslmode=require` pour les hôtes non locaux. N'ouvrez pas le port 5432 à tout le réseau ou à Internet.
4. Vérifier que la version déployée de YelenNotes contient le pilote `psycopg`. Pour le lancement depuis les sources, installer `requirements.txt`; pour l'édition portable, reconstruire le paquet à partir de la spécification PyInstaller mise à jour. Une ancienne EXE compilée ne gagne pas le pilote en mettant simplement PostgreSQL sur le PC.

**Migrer depuis SQLite :**
1. Faire une sauvegarde SQLite vérifiée et conserver une copie hors serveur. Arrêter les saisies pendant la courte fenêtre de migration; ne pas lancer deux instances.
2. Se connecter comme **Super Admin**, puis ouvrir **Administration & Sécurité → Sauvegardes SQLite → Moteur de base de données**.
3. Saisir hôte, port, base vide, utilisateur et mot de passe; cliquer **Tester PostgreSQL**. La saisie des identifiants doit venir du serveur lui-même ou passer par HTTPS.
4. Ressaisir les paramètres dans le formulaire de migration, taper `MIGRER`, puis confirmer. YelenNotes fait une sauvegarde pré-migration, transfère les tables et vérifie les nombres de lignes et les contraintes avant d'enregistrer le moteur.
5. Le serveur programme un redémarrage. Si l'interface demande un redémarrage manuel, arrêtez et relancez le service YelenNotes; ne supprimez pas la base SQLite d'origine. Confirmez ensuite dans la page Sauvegardes que PostgreSQL est le moteur actif.

```mermaid
flowchart TD
    A[Préparer service PostgreSQL et base vide] --> B[Test réel hôte, port, base et compte]
    B -->|échec| B1[Corriger service, réseau, TLS ou droits]
    B1 --> B
    B -->|succès| C[Sauvegarde SQLite vérifiée]
    C --> D[Copie transactionnelle et contrôles]
    D --> E{Tout est validé ?}
    E -->|non| F[Annuler : SQLite reste actif]
    E -->|oui| G[Enregistrer configuration protégée]
    G --> H[Redémarrer YelenNotes]
    H --> I[PostgreSQL actif]
    I -. SQLite antérieur conservé, mais figé .-> J[Ne contient pas les saisies ultérieures]
```

**Sauvegardes et restauration avec PostgreSQL :**
- Les sauvegardes manuelles, automatiques et `PRE_RESTORE` sont désormais adaptées au moteur actif. Les archives PostgreSQL sont des sauvegardes logiques dans le format YelenNotes (ZIP contenant des données JSONL), pas des dumps natifs `pg_dump`.
- Le ZIP contient des données non chiffrées au repos : protégez le dossier de sauvegarde par ACL et chiffrement du volume. Pour le transport, exportez en `.ovb` chiffré AES-GCM; conservez la phrase secrète séparément. Limite de sauvegarde logique : 512 Mio d'archive décompressée (les données seules PostgreSQL sont plafonnées à 495 Mio pour garder de la marge).
- Restaurez en important un ZIP ou `.ovb` correspondant au moteur actif. Avant remplacement, YelenNotes crée une archive `PRE_RESTORE`; la restauration PostgreSQL s'exécute dans une transaction et refuse une révision Alembic différente ou un schéma contenant des tables non prises en charge.
- SQLite et PostgreSQL ne sont pas interchangeables dans l'écran de restauration. La copie SQLite gardée après migration est un instantané antérieur, pas une réplique; il n'existe pas de bouton de retour automatique vers SQLite. Planifiez la stratégie de retour avant toute utilisation réelle de PostgreSQL.

### 4.6. Emplois du temps — licence Réseau Multiposte

Le module **Organisation pédagogique → Emplois du temps** est réservé à une licence Réseau Multiposte active; il est désactivé en monoposte, même si une disponibilité est modifiée dans la matrice de fonctionnalités. Il couvre les classes du primaire et du post-primaire et secondaire. Les administrateurs de l'établissement ou directeurs disposant des droits appropriés créent, modifient et suppriment les créneaux; les enseignants réseau autorisés les consultent pour leurs classes accessibles. Les chevauchements de classe, d'enseignant et de salle sont contrôlés à l'enregistrement. Les emplois du temps hebdomadaires sont rattachés à une année scolaire; une année clôturée passe en lecture seule.

Pour utiliser ce module, activez une licence Réseau Multiposte valide, configurez les classes et matières des cycles concernés, attribuez les droits `timetables.view/create/update/delete` aux rôles gestionnaires souhaités, puis ouvrez la page Emplois du temps depuis le menu Organisation pédagogique. Le module ne remplace pas le calendrier des congés, les événements datés ni la gestion des remplacements ponctuels.

## 5. Installation depuis le code source (Windows)

Le dépôt propose des scripts d'installation et de compilation à la racine. Une connexion Internet est requise pendant l'installation initiale des dépendances et, selon le script, pour récupérer Python; après préparation, l'application fonctionne hors ligne.

- **Installer et lancer** : exécutez `1_Installer_et_Lancer_Directement.bat` depuis la racine du dépôt.
- **Compiler l’application Windows** : exécutez `2_Compiler_Dossier_Portable_EXE.bat`; le résultat est le dossier autonome `dist/YELEN-NOTES/`, contenant `YelenNotes.exe`. Pour une nouvelle école cliente qui n’a pas Python, c’est le format compilé à privilégier.
- **Préparer un Kit Client École source** : exécutez `3_Generer_Kit_Client_Ecole.bat` depuis l’édition **Super Admin de déploiement**; le ZIP est créé dans `dist/YelenNotes-Client-Ecole.zip`. Il sert d’alternative au dossier compilé, pas d’étape obligatoire supplémentaire.

Utilisez les scripts d’une version officielle validée; ne produisez pas de paquet de production depuis un arbre de travail non validé. La compilation exige Internet sur l’ordinateur de préparation pour installer Python ou les dépendances manquantes. Le dossier compilé fonctionne ensuite sur Windows 10/11 64 bits sans Python ni connexion Internet. Pour le kit source, le premier démarrage peut nécessiter Python et le téléchargement des dépendances.

### 5.1 Déployer une installation dédiée à une école cliente

1. Depuis la version de déploiement du Super administrateur, choisissez **un seul format** : lancez `2_Compiler_Dossier_Portable_EXE.bat` pour produire l’application prête à l’emploi, ou `3_Generer_Kit_Client_Ecole.bat` pour produire le kit source ZIP.
2. Pour le format compilé, copiez **tout le dossier** `dist/YELEN-NOTES/` sur le disque local fixe de l’ordinateur de l’école; ne transmettez pas uniquement `YelenNotes.exe`. Pour le kit source, transmettez `dist/YelenNotes-Client-Ecole.zip`, puis extrayez-le sur le poste client.
3. Au premier lancement, relevez l’empreinte matérielle affichée (ou téléchargez la demande d’activation) et transmettez-la au Super administrateur. Celui-ci émet la licence `.ylic` correspondant au poste et au mode choisi (monoposte ou multiposte réseau); importez cette licence sur le poste client pour le déverrouiller.
4. La licence étant liée à l’ordinateur, ne déplacez pas le dossier client sur un autre PC après activation. Toute réinstallation ou migration matérielle doit être préparée avec le Super administrateur.
5. Les baux sont facultatifs et désactivés par défaut. Une fois configurés, les postes peuvent renouveler leur bail par HTTPS de temps en temps ou par échange de fichiers JSON; aucune connexion permanente n'est nécessaire. Pour un site isolé, téléchargez la demande depuis l'écran d'activation; le Super administrateur la traite dans **Administration → Licences** sur l'installation de déploiement, puis le poste importe la réponse signée. Tant que l'autorité n'est pas configurée, laissez `authority_url` vide et `lease_enabled = false`. **Avant toute nouvelle émission de licence ou de bail, consultez l'alerte de sécurité** : une clé privée de déploiement suivie dans le dépôt public doit être remplacée par une procédure compatible. Ne désactivez pas les installations existantes et ne supprimez pas leurs données pendant cette préparation. Une machine isolée ne reçoit une révocation qu'à l'import d'une réponse ou à l'expiration de son bail.

**Option sans abonnement :** le chemin le plus simple est l'échange de fichiers signé par clé USB; il ne demande ni serveur public ni connexion permanente des postes scolaires. Si un renouvellement HTTPS est souhaité, l'hébergement sur un ordinateur déjà disponible peut éviter des frais d'hébergement et de domaine, mais demande une connexion entrante, un nom DNS et une configuration TLS. Les conditions et la procédure sont décrites dans [Hébergement de l'autorité sans frais](HEBERGEMENT_AUTORITE_LICENCE_SANS_FRAIS_FR.md). N'exposez jamais l'interface d'administration ni une base de données scolaire au public. Le guide explique également les protections qui doivent être achevées avant l'ouverture publique.

Si l’école utilise déjà un serveur multiposte central, installez l’application uniquement sur le serveur : les autres ordinateurs se connectent par navigateur à l’adresse du serveur et n’ont pas besoin du Kit Client ni d’une copie de l’application.

### Protection de l’installation Super Admin

Le Kit Client et le dossier compilé destinés à une école cliente ne contiennent pas la clé privée du Super administrateur. Ils ne peuvent donc pas remplacer ou réinstaller l’installation Super Admin. Conservez une copie séparée et sauvegardée de l’installation maîtresse et de ses éléments de signature; ne distribuez jamais sa clé privée.

## 6. Première configuration de l'établissement

Après le premier démarrage, connectez-vous avec le compte administrateur initial et :

1. Remplacez tout mot de passe temporaire par un secret robuste et unique; créez ensuite un compte individuel par personne.
2. Renseignez le nom, la localité, la CEB et les coordonnées de l'école.
3. Créez l'année active, les dates de référence, les périodes et leurs états.
4. Créez les classes, titulaires, matières, coefficients, barèmes et règles d'appréciation conformément aux décisions pédagogiques de l'école.
5. Importez les élèves à l'aide du modèle fourni; vérifiez les doublons et chaque inscription.
6. Effectuez une première sauvegarde vérifiée du moteur actif, puis vérifiez l'export et la procédure de restauration sur un environnement d'essai.

Une base de production neuve doit être paramétrée par l'établissement. N'utilisez pas la base de démonstration comme base réelle.

### 6.1. Navigation et identité visuelle OviCloud

Le menu latéral affiche le logo OviCloud et les rubriques autorisées selon le compte connecté. Sur un grand écran, le bouton de la barre supérieure réduit ou développe le menu; sur mobile, le bouton menu ouvre un panneau qui se ferme après le choix d'une page, au toucher de l'arrière-plan ou avec Échap. Le groupe de la page courante s'ouvre automatiquement. Si une rubrique attendue manque, vérifiez d'abord le rôle, les permissions, la licence et l'établissement actif avant de modifier la configuration.

## 7. Vérification de fonctionnement et diagnostic

- Depuis le serveur, vérifiez que l'interface répond à l'adresse locale.
- Depuis un client LAN, vérifiez l'accès à l'adresse IP du serveur.
- Vérifiez l'année active, le nom de l'établissement et la version dans l'application.
- Depuis un compte doté des permissions d’administration ou d’audit, consultez le panneau **Santé du serveur local** du tableau de bord : il indique le mode, le port, la durée d’activité, la licence évaluée au démarrage, les sauvegardes automatiques et le dernier état d’autodémarrage Windows. Son affichage confirme que l’application répond à la requête locale; il ne teste pas l’accès depuis Internet.
- Le lien **Assistant de reprise** contrôle l’intégrité de la base et vérifie la dernière archive enregistrée en lecture seule. Il ne crée ni sauvegarde, ni restauration, ni redémarrage automatique. Consultez sa documentation avant toute intervention.
- Contrôlez l'intégrité du moteur actif dans l'interface. Depuis les sources, `python run.py --check-db --data-dir <dossier>` vérifie SQLite ou PostgreSQL selon la configuration.
- En cas d'échec réseau, vérifiez d'abord le processus serveur, l'adresse IP actuelle, le profil réseau privé, le pare-feu et l'accès des deux postes au même LAN.
- Consultez les journaux depuis l'écran **Journaux & Diagnostic**. Ne partagez pas de fichiers de données ou d'informations nominatives lors d'une demande de support.

Ne supprimez pas la base pour résoudre un problème de démarrage. Faites intervenir l'administrateur et suivez la procédure de récupération.

## 8. Sauvegardes, mises à jour, arrêt et reprise

Avant le passage en production, définissez un responsable des sauvegardes et testez une restauration sur un environnement de test. Créez des sauvegardes périodiques du moteur actif avec les outils intégrés, exportez une copie hors serveur et protégez-la contre l'accès non autorisé. Avant chaque mise à jour, effectuez et vérifiez une sauvegarde.

La version qui introduit la suspension temporaire des établissements ajoute les champs de suspension au schéma par migration Alembic. Comme pour les autres évolutions, laissez l'application appliquer la migration au démarrage selon la procédure de mise à jour; ne modifiez pas ces colonnes manuellement. Sur un serveur multi-postes, arrêtez l'instance avant la mise à jour et ne redémarrez qu'après application du paquet complet. Le Super administrateur peut ensuite suspendre un établissement avec une date de fin et un motif depuis **Administration & Sécurité → Rôles & Permissions → Établissements**; l'expiration est automatique et la levée anticipée reste disponible dans cette page. Sauvegardez avant le déploiement et vérifiez l'accès des établissements autorisés après la reprise.

![Capture de référence de la page Sauvegardes en mode démonstration — données fictives](images/07-sauvegardes.png)

*Capture d'une ancienne vue SQLite : elle illustre l'historique et la politique de sauvegarde, mais ne montre pas la nouvelle carte moteur. Pour le formulaire PostgreSQL, voir le schéma documentaire ci-dessus.*

### Protection des données au repos (poste serveur et supports)

La base SQLite ou le cluster PostgreSQL, les journaux et les PDF/XLSX peuvent contenir des renseignements personnels. Ils ne sont pas chiffrés individuellement par l'application. Sur Windows, activez **BitLocker** sur le disque système ou le volume qui héberge `<DOSSIER_DONNÉES>`; conservez la clé de récupération hors du poste et séparément des sauvegardes. Sur les clés USB ou disques externes transportant des archives, utilisez **BitLocker To Go** ou un support chiffré équivalent.

- Faites fonctionner OviCloud Notes sous un compte Windows dédié, non administrateur au quotidien, avec mot de passe robuste et verrouillage automatique du poste.
- Limitez par les permissions Windows l'accès au dossier de données, aux exports et aux sauvegardes aux administrateurs autorisés. N'accordez pas un accès « Tout le monde ».
- Protégez les supports amovibles contre la perte et le vol; effacez les supports hors d'usage de façon sécurisée.
- Vérifiez périodiquement qu'une copie de sauvegarde chiffrée peut être restaurée avec la clé ou le secret conservé séparément. Sans cette clé, les sauvegardes ne seront pas récupérables.

L'activation de BitLocker, la gestion des clés de récupération et les ACL Windows sont des tâches d'administration du poste, pas des fonctions de chiffrement offertes par OviCloud Notes.

Pour les détails d'archivage, de restauration selon le moteur actif, de récupération du compte et de mise à jour, consultez [Procédure de sauvegarde, restauration et mise à jour](PROCEDURE_SAUVEGARDE_MISE_A_JOUR_FR.md). Les imports hors ligne comme les mises à jour en ligne exigent désormais un paquet signé Ed25519 et la clé publique de confiance préprovisionnée dans `config/ovicloud_update_pub.pem`; les ZIP historiques non signés sont refusés. La procédure réservée au Super Admin, responsable de la clé de publication, décrit sa génération/protection et la création des assets signés : [Signature des mises à jour](PROCEDURE_SIGNATURE_MISES_A_JOUR_FR.md). Ne générez pas une clé propre à une école et ne tentez pas de remplacer les clés de licence Super Admin.

Pour arrêter le serveur, utilisez la procédure d'arrêt du lanceur ou fermez-le proprement comme indiqué par sa console. Un arrêt propre préserve les transactions. À la reprise après panne, vérifiez l'intégrité depuis l'interface et créez une sauvegarde avant toute opération de restauration.

---

**Fin du guide de déploiement · OviCloud Notes v1.8.68**
