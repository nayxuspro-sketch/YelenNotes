# Procédures de Sauvegarde, Restauration, Récupération et Mise à Jour — OviCloud Notes

<table>
  <tr>
    <td width="62" valign="middle"><img src="../resources/static/images/ovicloud-mark.png" alt="" width="48"></td>
    <td valign="middle"><strong>OVICLOUD NOTES</strong><br><sub>GUIDE ADMINISTRATION · FRANÇAIS</sub></td>
    <td align="right" valign="middle"><a href="GUIDES_OVICLOUD_FR.md">Tous les guides</a></td>
  </tr>
</table>

---

## Sommaire

- [1. Sauvegarde des données scolaires](#1-sauvegarde-des-données-scolaires)
- [2. Restauration d'une sauvegarde](#2-restauration-dune-sauvegarde)
- [3. Contrôle après coupure électrique ou arrêt brutal](#3-contrôle-après-coupure-électrique-ou-arrêt-brutal)
- [4. Procédure de récupération du compte Administrateur](#4-procédure-de-récupération-du-compte-administrateur)
- [5. Procédure de mise à jour du logiciel sans perte de données](#5-procédure-de-mise-à-jour-du-logiciel-sans-perte-de-données)

---

## 1. Sauvegarde des données scolaires

OviCloud Notes crée une sauvegarde cohérente selon le moteur actif : API transactionnelle SQLite (`sqlite3.Connection.backup()`) avec `PRAGMA integrity_check`, ou snapshot logique PostgreSQL dans une transaction `REPEATABLE READ`. Les deux formats sont emballés en ZIP YelenNotes et contrôlés par SHA-256. L'empreinte détecte une altération accidentelle; seule, elle ne prouve pas l'origine de l'archive. Les archives PostgreSQL utilisent le format logique YelenNotes, pas `pg_dump`.

### 1.1. Sauvegarde automatique
- Activée par défaut toutes les **24 heures** (modifiable dans **Administration & Sécurité → Sauvegardes SQLite**).
- S'applique au moteur actif, SQLite ou PostgreSQL; conserve les **15 dernières générations** automatiques (nombre paramétrable) dans le dossier de sauvegarde choisi.

### 1.2. Sauvegarde manuelle et copie sur clé USB (fortement recommandée)
À la fin de chaque semaine de saisie et impérativement avant/après la clôture d'un trimestre :
1. Ouvrez le menu **Sauvegardes & Restauration** (profil Administrateur ou Directeur).
2. Saisissez un libellé explicite (ex. *« Fin saisie T1 CM2 »*).
3. Vous pouvez soit :
   - Recommandé : laisser la destination directe vide, cliquer sur **« Lancer la sauvegarde vérifiée »**, puis choisir **« Export chiffré (USB) »** dans l'historique. Saisissez une phrase secrète d'au moins 16 caractères deux fois; le navigateur télécharge un fichier `.ovb` protégé par AES-256-GCM. La phrase secrète n'est pas enregistrée : conservez-la séparément du support, sinon la récupération est impossible.
   - Une destination directe sur clé USB ou disque externe écrit un ZIP non chiffré par l'application; n'utilisez ce mode que sur un volume BitLocker déverrouillé et protégé.

---

## 2. Restauration d'une sauvegarde

Seul un **Super Admin** peut exécuter une restauration :
1. Ouvrez **Sauvegardes & Restauration** et descendez à la section **Restauration d'une sauvegarde**.
2. En mode SQLite, sélectionnez une archive dans la liste ou importez un `.zip` / `.ovb`. En mode PostgreSQL, importez le fichier d'archive PostgreSQL `.zip` ou `.ovb` depuis le formulaire (la sélection de sauvegardes SQLite est masquée). Pour un `.ovb`, saisissez la phrase secrète utilisée lors de l'export; elle n'est jamais récupérable depuis l'application. Limite de transport chiffré : 520 Mio.
3. Tapez exactement le mot **`RESTAURER`** dans le champ de confirmation puis validez.
4. Déroulement automatique sécurisé :
   - Contrôle préalable de l'archive, du SHA-256 et du contenu correspondant au moteur actif; les chemins de traversée sont refusés. En PostgreSQL, la révision Alembic et les tables/colonnes doivent correspondre au schéma actif; les données sont restaurées transactionnellement. Les ZIP sont plafonnés à 512 Mio décompressés.
   - Création automatique d'une sauvegarde de secours de la base actuelle (`PRE_RESTORE`).
   - Restauration de la base et des logos, puis contrôle post-restauration adapté au moteur.
   - Second contrôle d'intégrité après restauration et journalisation dans `audit_logs`.

---

## 3. Contrôle après coupure électrique ou arrêt brutal

En SQLite, le mode journal **WAL (`Write-Ahead Logging`)** rejoue ou annule les transactions inachevées au redémarrage; PostgreSQL applique son propre journal transactionnel. Pour vérifier explicitement l'état du moteur actif après une coupure :
- **Depuis l'interface :** connectez-vous en Administrateur et ouvrez **Sauvegardes & Restauration** ou **Journaux & Diagnostic** : le badge **« Intégrité base active : OK »** confirme que le moteur actif répond et passe ses contrôles.
- **En ligne de commande sur le serveur :**
  ```bat
  YelenNotes.exe --check-db
  ```
  Le programme affiche le moteur actif puis son résultat (SQLite : `PRAGMA integrity_check`; PostgreSQL : connexion et état des contraintes; code retour `0` si le contrôle réussit). Si une corruption matérielle du disque était détectée, restaurez la dernière sauvegarde vérifiée : importez le `.ovb` avec sa phrase secrète ou un ancien `.zip` depuis un support BitLocker.

---

### 3.1. Archivage et vérification du journal d'audit

Pour conserver une copie HMAC hors de la base active, créez au préalable un dossier sur un volume ou emplacement indépendant, protégé par des ACL, puis ouvrez une invite de commandes dans le dossier de l'application :

```bat
YelenNotes.exe --archive-audit "E:\OviCloudAudit"
```

L'exécutable journalise l'export, crée un fichier JSONL sans écraser une archive existante et vérifie son intégrité avant de confirmer la réussite. Pour revérifier une archive :

```bat
YelenNotes.exe --verify-audit "E:\OviCloudAudit\journal-audit-<horodatage>.jsonl"
```

La vérification doit utiliser le secret de la même installation; le HMAC n'est pas une signature publique. Protégez et sauvegardez ce secret séparément. Planifiez la commande avec le Planificateur de tâches Windows selon la fréquence voulue; définissez la rétention selon la politique de l'établissement. La destination ne doit pas se trouver dans le dossier programme ni dans les données actives.

## 4. Procédure de récupération du compte Administrateur

Si l'administrateur de l'école a oublié son mot de passe ou si son compte est verrouillé :
1. Accédez physiquement au poste serveur Windows de l'école.
2. Ouvrez une **Invite de commandes** dans le dossier `YELEN-NOTES\`.
3. Exécutez :
   ```bat
   YelenNotes.exe --reset-admin admin
   ```
   *(Remplacez `admin` par l'identifiant du compte administrateur concerné ; s'il n'existe pas, il sera recréé avec les droits Administrateur.)*
4. Saisissez deux fois un nouveau mot de passe d'au moins 12 caractères. L'opération déverrouille immédiatement le compte et trace un événement `ADMIN_RECOVERY_CLI` dans le journal de sécurité.

---

## 5. Procédure de mise à jour du logiciel sans perte de données

Parce que les données scolaires (`C:\ProgramData\YelenNotes\`) sont strictement séparées du dossier du programme (`YELEN-NOTES\`), une mise à jour ne supprime jamais les notes ni l'historique :

> **Important — mises à jour signées :** le module intégré n'accepte désormais que les enveloppes Ed25519 signées et la clé publique de confiance préprovisionnée. Cette procédure de remplacement manuel de dossier ne vérifie pas elle-même la signature du programme : ne l'utilisez que pour un déploiement exceptionnel réalisé par un administrateur autorisé, à partir d'un paquet transmis par un canal authentifié et dont l'empreinte a été vérifiée séparément. N'utilisez jamais un ZIP historique ou reçu d'une source non contrôlée. La procédure de signature dédiée est décrite dans [Signature des mises à jour](PROCEDURE_SIGNATURE_MISES_A_JOUR_FR.md).

1. **Arrêtez proprement** `YelenNotes.exe` sur le poste serveur.
2. Avant le remplacement, utilisez **Export chiffré (USB)** pour créer une copie `.ovb` et vérifiez que vous possédez sa phrase secrète. Ne copiez pas les ZIP locaux vers un support non chiffré; pour une copie intégrale du dossier, le support doit être BitLocker.
3. Si vous aviez personnalisé un fichier `config\yelen_notes.ini`, conservez-en une copie.
4. **Remplacez le dossier programme `YELEN-NOTES\`** par la nouvelle version fournie (et remettez votre fichier `config\yelen_notes.ini` le cas échéant).
5. Lancez le nouveau `YelenNotes.exe` :
   - Au démarrage, OviCloud Notes détecte la base existante, crée automatiquement une sauvegarde préalable `PRE_MIGRATION`, applique les migrations de schéma Alembic éventuelles sans écraser les données, puis ouvre l'application à jour.
   - Vérifiez la nouvelle version affichée en haut à gauche de l'écran et dans **Journaux & Diagnostic**.

La candidate v1.8.6 ajoute une migration Alembic additive avec deux champs nullable pour les suspensions temporaires d'établissement. Elle ne remplace ni ne supprime les données scolaires. Ne créez pas ces colonnes à la main; laissez l'application appliquer la migration après la sauvegarde préalable. Après une suspension, les connexions des établissements concernés sont refusées, les sessions actives sont bloquées à leur prochaine requête et les droits reviennent automatiquement à l'échéance. Le Super administrateur et les périmètres non suspendus d'un compte multi-établissements restent utilisables.
