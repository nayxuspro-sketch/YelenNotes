# Procédures de Sauvegarde, Restauration, Récupération et Mise à Jour — OviCloud Notes

---

## 1. Sauvegarde des données scolaires

OviCloud Notes réalise ses sauvegardes à chaud via l'API transactionnelle officielle de SQLite (`sqlite3.Connection.backup()`), garantissant un fichier cohérent même si l'application est en cours d'exécution, suivi d'un contrôle systématique `PRAGMA integrity_check` et d'un calcul d'empreinte `SHA-256`. Cette empreinte aide à détecter une corruption accidentelle; seule, elle ne prouve pas l'origine de l'archive et ne remplace pas le chiffrement ou la protection du support.

### 1.1. Sauvegarde automatique
- Activée par défaut toutes les **24 heures** (modifiable dans **Sauvegardes & Restauration**).
- Conserve les **15 dernières générations** automatiques (nombre paramétrable) dans `<DOSSIER_DONNÉES>\backups\`.

### 1.2. Sauvegarde manuelle et copie sur clé USB (fortement recommandée)
À la fin de chaque semaine de saisie et impérativement avant/après la clôture d'un trimestre :
1. Ouvrez le menu **Sauvegardes & Restauration** (profil Administrateur ou Directeur).
2. Saisissez un libellé explicite (ex. *« Fin saisie T1 CM2 »*).
3. Vous pouvez soit :
   - Recommandé : laisser la destination directe vide, cliquer sur **« Lancer la sauvegarde vérifiée »**, puis choisir **« Export chiffré (USB) »** dans l'historique. Saisissez une phrase secrète d'au moins 16 caractères deux fois; le navigateur télécharge un fichier `.ovb` protégé par AES-256-GCM. La phrase secrète n'est pas enregistrée : conservez-la séparément du support, sinon la récupération est impossible.
   - Une destination directe sur clé USB ou disque externe écrit un ZIP non chiffré par l'application; n'utilisez ce mode que sur un volume BitLocker déverrouillé et protégé.

---

## 2. Restauration d'une sauvegarde

Seul un **Administrateur** peut exécuter une restauration :
1. Ouvrez **Sauvegardes & Restauration** et descendez à la section **Restauration d'une sauvegarde**.
2. Sélectionnez une archive dans la liste ou importez un ancien fichier `.zip` / un fichier chiffré `.ovb`. Pour un `.ovb`, saisissez la phrase secrète utilisée lors de l'export; elle n'est jamais récupérable depuis l'application. Limite de transport chiffré : 64 Mio.
3. Tapez exactement le mot **`RESTAURER`** dans le champ de confirmation puis validez.
4. Déroulement automatique sécurisé :
   - Contrôle préalable de l'archive ZIP, du `SHA-256` et de l'intégrité SQLite (`PRAGMA integrity_check`); seuls la base, le manifeste et les logos aux chemins sûrs sont admis, les chemins de traversée sont refusés. La décompression est plafonnée à 512 Mo et chaque logo à 16 Mo.
   - Création automatique d'une sauvegarde de secours de la base actuelle (`PRE_RESTORE`).
   - Restauration atomique de la base et du logo.
   - Second contrôle d'intégrité SQLite après restauration et journalisation dans `audit_logs`.

---

## 3. Contrôle après coupure électrique ou arrêt brutal

Grâce au mode journal **SQLite WAL (`Write-Ahead Logging`)**, SQLite rejoue ou annule automatiquement les transactions inachevées lors du redémarrage suivant. Pour vérifier explicitement l'intégrité de la base après une coupure de courant :
- **Depuis l'interface :** connectez-vous en Administrateur et ouvrez **Sauvegardes & Restauration** ou **Journaux & Diagnostic** : le badge **« Intégrité base active : OK »** confirme la bonne santé du fichier.
- **En ligne de commande sur le serveur :**
  ```bat
  YelenNotes.exe --check-db
  ```
  Le programme affiche `Résultat PRAGMA integrity_check : ok` (code retour `0`). Si une corruption matérielle du disque était détectée, restaurez la dernière sauvegarde vérifiée : importez le `.ovb` avec sa phrase secrète ou un ancien `.zip` depuis un support BitLocker.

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
