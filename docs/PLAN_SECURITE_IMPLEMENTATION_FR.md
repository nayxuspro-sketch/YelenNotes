# Plan d’implémentation priorisé — Renforcement de la sécurité d’OviCloud Notes

**Périmètre :** application OviCloud Notes v1.5.0 · monoposte Windows et déploiement multiposte LAN
**Statut après la recette Windows :** la clé publique de mise à jour a été reçue, validée (ID `OVC-UPD-1350CD8C7FC9F1BC1EE1EFAF0DF6FC0C5BCECDBA4DC74EB8A30129EC324A2445`) et placée dans `config/ovicloud_update_pub.pem`; aucun secret privé n’a été transmis au dépôt. Le propriétaire a compilé le candidat Windows v1.5.1 et confirmé la présence de la clé et du helper. Le démarrage isolé sur le port 5051 a répondu HTTP 200. Une première tentative de bascule a été refusée en présence d’une seconde instance; après correction, le helper a réussi une bascule de dossier simulée vers un clone étiqueté v1.5.2, a redémarré l’application et conservé le rollback. Cette recette **ne couvre pas** encore la signature via la route en ligne ni le rollback après échec de santé. Le candidat v1.5.1 ayant aussi été lancé une fois sans `--data-dir`, il a pu migrer la base par défaut : sa révision Alembic `4d5e6f7a8b9c` n'est pas connue du code v1.5.0, ce qui peut empêcher son démarrage. L'outil de compatibilité strictement borné à cette révision a été exécuté avec succès par le propriétaire; il a créé sa sauvegarde, ramené uniquement le marqueur à `3c4d5e6f7a8b` et conservé la colonne `auth_version` et ses valeurs. Le propriétaire confirme que v1.5.0 démarre désormais; conserver la sauvegarde créée. Un nouveau démarrage de la version candidate sur la même base peut avancer de nouveau la révision et rendre v1.5.0 incompatible. Restent : (1) tester le rollback contrôlé et la route signée de bout en bout sur copie; (2) publication pilote signée et inventaire de l’ancienne clé Super Admin/licence; (3) contrôles de site (ACL, restauration, archivage externe); TLS uniquement si le mode multiposte est retenu.

**Décision de sécurité sur les clés :** un fichier de configuration suivi par Git contient une ancienne clé privée de signature Super Admin; elle est considérée comme compromise et ne doit jamais servir aux mises à jour. Son inventaire/rotation reste séparé et doit préserver les licences existantes. La nouvelle clé Ed25519 est distincte. Le propriétaire a généré la clé privée chiffrée sur Windows, l’a gardée hors du dépôt et a transmis uniquement la clé publique; son ID a été recalculé dans le dépôt et correspond à l’identifiant affiché par le générateur. La clé publique est maintenant disponible pour les prochains builds, mais le build Windows qui l’embarque n’est pas encore produit ni validé.

**Décision d’implémentation :** `config/ovicloud_update_pub.pem` contient la clé publique fournie et validée. Aucun secret privé n’a été créé ou placé dans le dépôt. Les routes en ligne et hors ligne refusent les paquets non signés; les nouvelles installations doivent recevoir cette clé publique par un canal authentifié et les anciennes installations doivent conserver la même ancre de confiance. La vérification est activée par défaut dans le service; seul un appel interne explicitement autorisé peut choisir le mode non signé. Les routes utilisateur ne peuvent pas le désactiver.

## 1. État de départ et principes

La revue rapide a repéré des protections déjà en place : mots de passe hachés avec `scrypt`, protection CSRF, contrôle d’accès RBAC côté serveur, isolation des classes/établissements, verrouillage après échecs, expiration d’inactivité configurable, journaux d’audit et sauvegardes SQLite contrôlées.

Le plan vise à renforcer ces contrôles sans casser le fonctionnement local hors ligne, les installations historiques (`YelenNotes.exe`, `YELEN-NOTES`, `ecole.db`) ni le Kit Client École. Les changements touchant le réseau, le format des mises à jour ou les sauvegardes devront conserver une voie de migration et de récupération testée.

### Avancement de l’implémentation

- **Réalisé — sessions et mots de passe :** minimum 12 caractères et maximum 128 pour les nouveaux mots de passe, limitation en mémoire par IP et par couple IP/compte, réponse publique uniforme pour les comptes suspendus/verrouillés, et révocation par `auth_version` après changement de mot de passe, rôle, matrice de permissions, surcharge individuelle ou périmètre d’établissement/classe/élèves, ainsi qu'après activation/suspension administrative du compte (migration Alembic additive).
- **Réalisé — en-têtes et proxies :** en-têtes anti-framing et CSP en observation; `X-Forwarded-*` ignorés par défaut; confiance proxy explicite uniquement via `trusted_proxy_hops`; cookies `Secure`/HSTS conditionnés au HTTPS reconnu, en conservant `SameSite=Lax`; `/etat-sante` ne retourne plus que `ok`.
- **Réalisé — tests :** nouveaux scénarios transport, limitation, politique mot de passe, usurpation d’IP et invalidation de sessions dans `tests/test_auth_hardening.py`; régression de suspension ajustée au message public uniforme.
- **Partiellement réalisé — mise à jour signée :** manifeste canonique versionné, empreinte SHA-256 et signature Ed25519 détachée; vérification Ed25519 avant sauvegarde/extraction sur les routes source et sur le staging compilé; asset GitHub dédié `ovicloud-update-<tag>.zip`; outils hors ligne de génération de clé chiffrée et de signature, plus un générateur Windows autonome qui applique des ACL NTFS; dépendance figée et tests de paquet valide, clé absente, signature invalide et substitution de version. Un validateur ONEDIR et une préparation signée de la distribution sont raccordés à la route en ligne : extraction vers un staging voisin, conservation de `config/`, sauvegarde SQLite vérifiée et refus des paquets non signés. Un helper PowerShell externe attend l’arrêt du serveur, bascule les dossiers, vérifie le démarrage sur `/etat-sante` et restaure l’ancienne distribution en cas d’échec. **Recette Windows partielle :** le parseur PowerShell 5.1 a confirmé la syntaxe; une tentative concurrente a été refusée sans déplacement, puis le helper corrigé a réussi la bascule simulée d’un dossier ONEDIR, le redémarrage et le contrôle de santé sur la base isolée. Le dossier de la version précédente a été conservé. Restent le rollback sous échec contrôlé, le test de signature et de la route en ligne de bout en bout, la mesure de taille finale et les droits du dossier sur le build réel. Le build v1.5.0 installé n’a pas ce helper; une première installation manuelle du candidat demeure nécessaire. Restent aussi la publication d’une release pilote signée et la vérification de la clé publique dans chaque installation cible. Les ZIP historiques importés dans l’interface sont désormais refusés.
- **Partiellement réalisé — protection des sauvegardes :** validation stricte des ZIP, limites anti-bombe, restauration depuis un snapshot vérifié et export externe `.ovb` chiffré en flux AES-256-GCM avec dérivation Scrypt; la suite teste maintenant le transfert et la restauration dans une installation indépendante. Les `.zip` historiques restent importables. Les ZIP conservés localement ou dirigés directement vers un autre volume restent non chiffrés par l’application : BitLocker/ACL demeurent requis. L’export d’audit HMAC et l’outil d’archivage/vérification sont implémentés; restent l’ACL du dossier externe, la planification et la rétention opérationnelles.
- **Réalisé — isolation RBAC des scénarios sensibles :** les tests inter-établissements vérifient le refus d’accès direct aux exports Excel élèves, relevés PDF/Excel, bulletins PDF, classements PDF/Excel et tableaux synoptiques PDF/Excel, sans divulgation du nom de l’élève ciblé; ils vérifient aussi qu’un enseignant de A ne peut écrire une note dans B via l’API JSON, ni qu’un administrateur de A ne peut modifier/réinitialiser le compte d’un utilisateur de B. La combinaison d’une classe et d’une période d’une autre année est refusée pour les exports PDF/Excel de relevés, classements et tableaux synoptiques ainsi que les bulletins PDF. Le rôle personnalisé sans permission est testé en refus par défaut sur pages protégées et exports représentatifs, y compris les deux exports d’audit CSV/JSONL. **Tranches ajoutées :** l’administrateur de A est refusé sur les POST de modification de classe, matières, import d’élèves, paramètres d’année/période, statut/fiche d’élève et renumérotation d’une classe appartenant à B; les données de B restent inchangées. Le test a révélé puis corrigé un contrôle manquant dans le passage annuel : des IDs de classe forgés pouvaient exposer la classe source en GET et atteindre le transfert POST. Les deux classes sont désormais validées côté serveur; les accès croisés source→cible et cible→source sont refusés, tandis que le Super Admin conserve l’accès autorisé. Un autre test a révélé puis corrigé des mutations d’absence par identifiant : justification et suppression vérifient désormais l’affectation à la classe de l’enregistrement, pas seulement l’établissement. Un test inter-établissements supplémentaire vérifie que la validation et la suppression d’une écriture comptable de B par un administrateur de A sont refusées et ne modifient pas l’écriture. Les 4 tests du module `tests/test_rbac_centralized.py` passent après ces corrections; les routes ou objets ajoutés ultérieurement devront être accompagnés de leurs propres tests de régression.

La suite complète exécutée après les tranches récentes passe : **79 tests réussis** (`.venv/bin/pytest -q`), dont les tests d’authentification, de portabilité des sauvegardes, de signatures, d’archivage HMAC et la matrice RBAC. Les options d’archivage sont accessibles via `run.py`, mais leur présence dans un exécutable Windows distribué reste à valider par un build réel. Le validateur, la préparation de staging et l’orchestration sont couverts par tests unitaires; le helper PowerShell a réussi un swap simulé sur Windows, mais la route signée et le rollback sur échec restent à valider. Compilation Python et `git diff --check` sont propres. Restent la validation Windows de l’auto-mise-à-jour compilée, le packaging Windows et sa recette, la distribution de la clé publique authentifiée aux installations cibles, le pilote TLS si le mode multiposte est utilisé, ainsi que la configuration effective de l’archivage externe (ACL, planification, rétention). La limitation d’essais est en mémoire dans le processus Waitress : elle est conçue pour le déploiement mono-processus actuel et se réinitialise après redémarrage; un déploiement multi-worker nécessiterait un stockage partagé.

## 2. Ordre de priorité proposé

| Priorité | Chantier | Risque principal réduit | Décision préalable |
|---|---|---|---|
| **P0 — cadrage** | Choix TLS, signature des mises à jour et politique des clés | Éviter un déploiement inapplicable ou une perte de clé | Le Super Admin est responsable de la clé de publication; validation technique TLS et sauvegarde sûre de la clé |
| **P1** | Sécurisation du transport LAN et des réponses web | Écoute du trafic local, vol de session, intégration malveillante | Choix du modèle de certificat pour les écoles |
| **P1** | Signature cryptographique des mises à jour | Installation d’un paquet ZIP altéré ou d’origine incertaine | Choix de l’éditeur signataire et de la clé publique embarquée |
| **P1** | Authentification, sessions et limitation des essais | Deviner un mot de passe, conserver un accès après changement de droits | Validation de la politique de mots de passe et des délais |
| **P2** | Protection des fichiers, sauvegardes et journaux | Vol du poste, altération ou divulgation des données | Choix de chiffrement et de rétention compatibles avec Windows |
| **P2** | Tests systématiques d’isolation des données | Accès indu par identifiant direct ou export | Validation des scénarios de rôles/classes/établissements |

Les priorités sont une proposition : les lots **P1** peuvent être exécutés séparément après validation de leur prérequis.

## 3. Lots d’implémentation détaillés

### P0 — Décisions de conception et statut

Le plan de sécurité a été validé par le propriétaire du projet. Les choix d’implémentation retenus sont la signature Ed25519 distincte des clés de licence, le refus par défaut des paquets non authentifiés, l’activation explicite des proxies de confiance, et la protection opérationnelle des données au repos. Les paramètres propres au site (certificat TLS, ACL Windows et rétention) restent à configurer avant un déploiement de production. Le Super Admin est responsable de la clé de publication dédiée et de sa garde hors ligne.

1. **Transport HTTPS sur le LAN** : certificat d’autorité interne géré par l’école, ou terminaison TLS devant Waitress. Confirmer si l’installation monoposte continue en HTTP sur loopback. Ne pas exposer le port applicatif à Internet.
2. **Chaîne de confiance des mises à jour** : mécanisme de signature détachée et format de manifeste; identité de la personne/équipe qui détient la clé privée de publication; procédure de rotation et de révocation.
3. **Séparation des clés** : la clé de signature des mises à jour doit être distincte de la clé privée Super Admin utilisée pour les licences/éditions. Aucune clé privée ne sera copiée dans le dépôt public, le paquet client ou un kit client.
4. **Politique d’accès** : longueur minimale des mots de passe, seuils de limitation, durée maximale d’inactivité et comportement des sessions après changement de rôle/réinitialisation.
5. **Protection des données** : le chiffrement applicatif AES-GCM des exports `.ovb` est réalisé; confirmer BitLocker/ACL pour les sauvegardes locales, les copies directes et les supports, qui restent hors de ce chiffrement.

**Critère de sortie opérationnel :** le Super Admin génère et protège la clé dédiée hors ligne, authentifie et provisionne la clé publique par un canal indépendant, puis approuve les consignes TLS/ACL adaptées au site.

### P1 — HTTPS LAN, cookies et en-têtes de sécurité

**Fichiers pressentis**
- `run.py` et `yelen_notes/config.py` : configuration du mode TLS/URL de confiance, sans activer HTTPS par défaut sur le monoposte.
- `yelen_notes/__init__.py` : en-têtes de sécurité, gestion stricte des en-têtes proxy, détection du schéma réellement sécurisé.
- `config/yelen_notes.example.ini` et `packaging/Autoriser_PareFeu_Reseau_Prive.bat` : options et consignes LAN, selon l’architecture validée.
- `docs/GUIDE_INSTALLATION_DEPLOIEMENT_FR.md` : procédure de certificat, pare-feu et diagnostic mise à jour après validation.

**Travaux**
- Garder les cookies `HttpOnly` et `SameSite=Lax`; ajouter `Secure` uniquement lorsque le navigateur utilise réellement HTTPS. Ne pas abaisser la protection CSRF pour faire fonctionner le proxy.
- Fiabiliser `ProxyFix` : ne faire confiance qu’au proxy explicitement configuré et s’assurer qu’il remplace les en-têtes entrants plutôt que de les relayer aveuglément.
- Ajouter progressivement une CSP. D’abord `Content-Security-Policy-Report-Only` pour inventorier les scripts/styles intégrés, puis une politique appliquée compatible avec les ressources locales. Ajouter une protection contre l’intégration en iframe (`frame-ancestors`) et les autres en-têtes pertinents.
- Limiter la réponse publique de `/etat-sante` au strict nécessaire; ne pas y exposer d’information d’édition/version si elle n’est pas indispensable au contrôle de santé.

**Tests à ajouter/étendre**
- Nouveau `tests/test_security_headers_transport.py` : en-têtes présents; aucune directive CSP de production avant la phase report-only; cookie non `Secure` en HTTP local et `Secure` seulement en contexte HTTPS; `SameSite=Lax` conservé.
- Tester les en-têtes `X-Forwarded-*` forgés lorsque l’application est jointe directement et lorsqu’elle est derrière le proxy approuvé.
- Étendre `tests/test_security_concurrency_and_grades.py` : toutes les mutations restent protégées par CSRF dans les modes LAN/HTTPS.
- Test d’intégration de démarrage pour le scénario LAN documenté et accès d’un client du même réseau.

**Critères d’acceptation** : connexion et formulaires fonctionnent en monoposte HTTP local et en LAN HTTPS; aucune session ne passe par un cookie non sécurisé sur HTTPS; les tests CSRF restent verts; les postes LAN hors certificat approuvé ne reçoivent pas de données applicatives.

### P1 — Signature vérifiable des mises à jour

**Fichiers pressentis**
- `yelen_notes/services/update_signature.py` et `update_service.py` : enveloppe signée Ed25519, manifeste canonique, vérification avant toute sauvegarde/application; les routes utilisateur exigent la signature.
- `config/ovicloud_update_pub.pem` : clé publique de confiance provisionnée hors bande, distincte de `yelen_publisher_pub.json` et de la clé privée de déploiement; elle n’est jamais écrasée par un update.
- `tools/generate_update_signing_key.py` et `tools/sign_update_bundle.py` : génération hors dépôt d’une clé privée chiffrée et signature du ZIP release; asset nommé `ovicloud-update-<tag>.zip`.
- `packaging/yelen_notes.spec` : inclut la clé publique source si elle est présente; `update_service.py` cherche également la clé sous `_internal/config` pour les builds PyInstaller. L’inclusion réelle doit encore être vérifiée sur le build Windows.
- `requirements.txt` : `cryptography` et dépendances figées.
- `tests/test_online_updates.py` : scénarios de signature et de compatibilité.

**Travaux**
- Signer un manifeste liant version, nom du paquet et empreinte SHA-256 de l’archive. Vérifier la signature avant extraction, sauvegarde pré-mise à jour et écriture de fichiers.
- Rejeter une signature absente/invalide, une version qui ne correspond pas au manifeste, un paquet altéré ou un paquet signé avec une clé non approuvée. Conserver le contrôle des chemins, tailles, CRC, l’interdiction des retours de version et la sauvegarde `PRE_UPDATE`.
- Pour les mises à jour hors ligne, transporter le manifeste et sa signature avec l’archive; afficher clairement l’erreur sans appliquer partiellement le paquet.
- **Implémenté côté outil de publication** : `tools/sign_update_bundle.py` refuse désormais d’écraser un artefact signé existant sans `--force`; le remplacement explicite est atomique. Un test CLI confirme que le refus préserve l’artefact en place. La procédure documente le comportement.
- Prévoir la rotation de clé avec période de transition contrôlée et procédure de récupération hors ligne. Ne pas réutiliser une clé de licence comme clé d’update.

**Tests à ajouter**
- ZIP valide signé accepté en ligne et hors ligne; octet modifié, manifeste absent, mauvaise version, mauvaise clé ou signature tronquée rejetés avant toute écriture.
- Vérifier qu’un échec ne modifie ni le programme, ni la base, ni les licences/configurations locales; aucune sauvegarde « appliquée » ne doit masquer le rejet.
- Test de rotation de clé et test qu’un paquet client ne contient jamais de clé privée.

**Critères d’acceptation** : les routes de mise à jour de l’interface refusent tout paquet sans signature valide; le démarrage actuel reste compatible, mais les updates historiques non signés doivent être remplacés par un asset signé ou une procédure manuelle explicitement approuvée. Aucun secret privé n’est embarqué dans un artefact client. Avant publication, authentifier la clé publique par un canal indépendant puis la provisionner dans chaque installation existante; tester aussi la première installation et le build Windows.

### P1 — Authentification, politique de mot de passe et cycle de vie des sessions

**Fichiers pressentis**
- `yelen_notes/blueprints/auth.py` : compteur/réponse d’authentification et exigences de mot de passe.
- `yelen_notes/models/entities.py` et migrations Alembic : éventuellement un numéro de version de session par utilisateur, si nécessaire pour révoquer toutes ses sessions.
- `yelen_notes/security/__init__.py` : contrôle de la version/validité de session à chaque requête.
- `yelen_notes/config.py` : valeurs par défaut documentées; interface d’administration des paramètres seulement si le périmètre est accepté.
- Tests dans `tests/test_security_concurrency_and_grades.py` et nouveau `tests/test_auth_hardening.py`.

**Travaux**
- Relever le minimum du mot de passe à une longueur validée (proposition initiale : 12 caractères), autoriser les phrases de passe, rejeter les secrets très courants et plafonner la taille d’entrée pour éviter les abus de calcul. Garder `scrypt`; ne pas imposer de rotation périodique sans indice de compromission.
- Compléter le verrouillage par utilisateur par une limitation progressive par IP et par identifiant. Utiliser une courte temporisation, puis un délai croissant borné; éviter un verrouillage permanent facilement exploitable pour déni de service. Le mode hors ligne doit rester utilisable sans service externe.
- Uniformiser les réponses d’échec pour réduire la découverte des comptes, sans supprimer le signalement interne et l’audit.
- Invalider les sessions existantes après réinitialisation de mot de passe, désactivation ou changement de privilèges critique; forcer une nouvelle authentification pour les actions d’administration sensibles.
- Conserver le délai d’inactivité configurable et tester les bornes; ne pas confondre durée maximale du cookie et expiration d’inactivité.

**Tests à ajouter**
- Mots de passe trop courts/courants/exceptionnellement longs; phrases de passe valides; absence de régression scrypt et migration des anciens comptes.
- Tentatives réparties entre plusieurs IP/comptes, délais croissants et déblocage correct; aucune fuite d’existence du compte dans la réponse publique.
- Session précédente invalide après reset/désactivation/changement de rôle; expiration inactive respectée; connexion et mode démo toujours fonctionnels.

**Critères d’acceptation** : les comptes existants demeurent utilisables jusqu’au changement de mot de passe; les politiques n’entraînent pas de blocage global de l’école; récupération Super Admin CLI demeure possible et auditée.

### P2 — Sauvegardes, permissions disque et journal d’audit

**Fichiers pressentis**
- `yelen_notes/services/backup_service.py` : option de chiffrement authentifié des archives si la décision P0 l’exige; vérification obligatoire avant restauration.
- `yelen_notes/paths.py` et packaging Windows : permissions/ACL pour `secret_key.txt`, base, sauvegardes et clés locales; documentation des droits du compte serveur.
- `yelen_notes/services/audit_integrity.py` : export JSONL chaîné et authentifié; vérification et tests d’altération.
- `yelen_notes/blueprints/admin.py` : contrôles et messages de restauration/export.
- `tests/test_excel_pdf_backup_and_portability.py` et nouveau `tests/test_backup_security.py`.

**Travaux**
- Priorité opérationnelle : exiger et documenter le chiffrement complet du disque Windows et des supports amovibles; vérifier les ACL pour empêcher les autres comptes locaux de lire les archives et secrets.
- Si les sauvegardes doivent être protégées lorsqu’elles quittent le poste, ajouter un chiffrement authentifié (par exemple format versionné avec dérivation robuste de clé), avec clé/mot de passe non stocké dans la même archive. Tester la restauration et prévoir la récupération sans dépendre du poste d’origine.
- Ne pas traiter un simple SHA-256 dans la même archive comme preuve d’origine : il détecte une corruption accidentelle, mais ne protège pas contre une modification de l’archive par un acteur qui peut recalculer l’empreinte.
- **Implémenté (protection d’un export, pas du stockage actif)** : l’administration peut exporter les entrées visibles selon son périmètre en JSONL; chaque ligne est chaînée par HMAC-SHA-256, l’export est clôturé avec compte et empreinte finale authentifiés, et la clé est dérivée avec séparation de domaine du secret aléatoire applicatif. Le vérificateur rejette les altérations, une clé incorrecte et les exports tronqués; tests unitaires dédiés. L’export CSV historique reste disponible. L’export HMAC ne rend pas la table SQLite inviolable et dépend de la confidentialité du secret applicatif.
- **Archivage inclus dans l’exécutable** : `YelenNotes.exe --archive-audit <dossier-externe>` crée un instantané JSONL complet, journalise l’opération, vérifie le HMAC avant/après écriture et refuse tout écrasement; `YelenNotes.exe --verify-audit <fichier>` vérifie compte, chaîne et HMAC avec le secret de la même installation. Équivalents source disponibles dans `tools/archive_audit_logs.py`. Le dossier cible doit préexister et être hors du répertoire programme et des données actives. Tests couvrant les options packagées, l’écriture, la vérification, l’altération et le refus du dossier actif.
- **À faire sur site** : exécuter périodiquement l’outil vers un emplacement effectivement contrôlé séparément (ACL, idéalement écriture seule/WORM ou tiers indépendant), définir rétention et tâches planifiées, vérifier avec la même installation/clé et valider le flux RBAC en pilote. La clé HMAC dérive du secret applicatif : elle ne fournit pas une vérification publique/indépendante et la confidentialité du secret reste nécessaire. Minimiser les données personnelles dans les résumés.

**Tests à ajouter**
- Archive chiffrée avec mauvais mot de passe, altération de tag, archive tronquée et restauration correcte après déplacement sur un autre poste.
- Anciennes sauvegardes non chiffrées : comportement de lecture/restauration documenté et testé, sans migration destructive.
- ACL sur Windows dans un test d’intégration/packaging; vérification qu’aucune clé privée n’est écrite dans les sauvegardes ou kits clients.
- Détection d’une modification/suppression d’entrée dans une chaîne de journal et traitement d’un historique incomplet.

**Critères d’acceptation** : une restauration de contrôle est réussie avant activation; aucun mot de passe de sauvegarde n’est conservé à côté de l’archive; mise à jour et récupération ne perdent pas la clé Super Admin.

### P2 — Renforcement des tests d’autorisation et de l’exposition des données

**Fichiers pressentis**
- `tests/test_rbac_centralized.py`, `tests/test_security_concurrency_and_grades.py`, `tests/test_end_to_end_http_routes.py`.
- Routes à couvrir selon la matrice : `yelen_notes/blueprints/students.py`, `grades.py`, `reports.py`, `operations.py`, `admin.py`, `rbac_admin.py`.

**Travaux et tests**
- Pour chaque objet consultable par identifiant (élève, inscription, classe, période, bulletin, sauvegarde, compte), tester utilisateur autorisé, utilisateur d’une autre classe et utilisateur d’un autre établissement.
- Tester les exports PDF/Excel/CSV, téléchargements et actions AJAX autant que les pages HTML; un bouton masqué n’est pas un contrôle d’accès.
- Tester l’effet immédiat de la désactivation, suspension, retrait de rôle et changement de permissions, notamment en session déjà ouverte.
- Ajouter des tests de régression « accès refusé par défaut » pour les nouvelles routes et actions.

**Critères d’acceptation** : aucun identifiant manipulé ne permet de franchir le périmètre de classe/établissement; les réponses de refus ne divulguent pas de données d’un autre dossier; journalisation des actions sensibles maintenue.

## 4. Ordre de livraison et stratégie de déploiement

1. Le Super Admin finalise les paramètres opérationnels P0 (garde de la clé, certificat TLS, ACL et canaux de distribution) pour le site pilote.
2. Livrer la signature des mises à jour avant de déployer un changement de format de paquet.
3. Prototyper HTTPS sur un réseau de test et confirmer l’expérience de certification sur les postes clients avant de toucher à la configuration distribuée.
4. Livrer l’authentification en migration compatible avec les comptes existants.
5. Livrer chiffrement/ACL après un test complet de sauvegarde, déplacement et restauration.
6. Exécuter la suite complète, les tests de migration, le build Windows portable et une répétition de mise à jour/restauration sur copie de base.
7. Documenter les prérequis, options de retour arrière et procédure de support avant toute release.

Chaque lot doit être livré séparément, avec migration additive si nécessaire, sauvegarde vérifiée avant mise à jour et contrôle de compatibilité du Kit Client École. Ne jamais tester restauration, migration ou clé de signature sur la base réelle de l’établissement.

## 5. Décisions prises et prérequis encore ouverts

Le propriétaire a validé la poursuite du plan et délégué les arbitrages d’implémentation à l’agent, en privilégiant la compatibilité et le refus sûr. Le code passe **79 tests**. Le propriétaire a généré la clé privée chiffrée hors du dépôt; seule la clé publique a été fournie, son ID vérifié et le fichier public ajouté à `config/`. Le build candidat Windows v1.5.1 démarre en données isolées et le helper a réussi un swap simulé; restent le rollback provoqué, le parcours signé de bout en bout et le premier remplacement manuel de l’installation v1.5.0. Les jalons suivants sont : **(1)** publication d’une release pilote avec la clé privée conservée par le Super Admin et inventaire des licences avant toute rotation de l’ancienne clé; **(2)** ACL du répertoire de données et de l’archive, restauration déplacée de contrôle, planification et rétention; **(3)** pilote TLS seulement si le mode multiposte LAN est retenu. N’effectuer ces validations qu’avec copie de base et licence fictive.

La rotation de la clé privée historique de licence/Super Admin reste volontairement distincte : elle nécessite l’inventaire des licences déjà émises et une procédure de migration/réémission. Aucun changement automatique à ces clés n’est autorisé.

## 6. Mise à jour v1.8.6 — suspension temporaire d'établissement

Cette note complète l'état historique ci-dessus, qui décrit les jalons antérieurs et leur nombre de tests à cette époque. La version publiée v1.8.6 ajoute une suspension limitée dans le temps, configurable et levable par le Super administrateur, au moyen d'une migration Alembic additive. Le motif, l'échéance, l'acteur et les opérations de suspension/levée sont audités. L'authentification et les sessions actives sont contrôlées; les comptes multi-établissements conservent les périmètres encore accessibles, tandis que le Super administrateur reste exempté. L'échéance est évaluée à chaque contrôle, sans tâche de fond.

La suite Linux complète vérifiée pour cette candidate passe **250 tests**. Cela ne remplace pas le build ni la recette pilote sous Windows. La clé privée de signature existante doit rester hors du dépôt; la publication devra utiliser la clé compatible déjà provisionnée et sa configuration sécurisée existante, sans génération ni rotation de clé pour cette fonctionnalité. Avant toute diffusion générale, conserver les contrôles de recette Windows, de licence et de retour arrière déjà requis par les procédures.

## 7. Mise à jour v1.8.8 — granularité RBAC sur les fiches vierges

La version publiée v1.8.8 ajoute `grades.print_blank_sheet` comme permission `PRINT` indépendante de `grades.view` et des permissions de saisie. L'interface masque l'action si le droit manque; la route applique aussi le contrôle côté serveur. Le droit est ajouté au catalogue RBAC au démarrage, sans migration de schéma. Les rôles personnalisés restent en refus par défaut pour cette permission; les rôles réseau ne reçoivent pas l'impression, conformément à leur périmètre. L'affichage de libellés pour chaque permission rend les réglages de la matrice plus explicites. Les 251 tests Linux passent; une recette visuelle Windows reste requise pour confirmer la lisibilité et les cas de refus.

## 8. Mise à jour v1.8.9 — accès Directeur aux mises à jour signées

La version publiée v1.8.9 ajoute les permissions RBAC distinctes `online_updates.check` et `online_updates.install`. Le rôle prédéfini Directeur reçoit ces droits; le rôle Administrateur d’établissement en est explicitement exclu par défaut. La consultation, l’installation en ligne et l’import d’un paquet passent par des contrôles serveur et restent soumis aux fonctionnalités de licence. Les vérifications Ed25519, la sauvegarde avant écriture et les protections anti-retour arrière ne sont pas modifiées. Les rôles personnalisés ne reçoivent pas automatiquement les nouveaux droits. Les 252 tests Linux passent; le build Windows, les tests et la signature Ed25519 ont réussi via le workflow de publication. Une recette pilote manuelle sous Windows reste recommandée avant diffusion générale.
