# OviCloud Notes

<table>
  <tr>
    <td width="66" valign="middle"><img src="resources/static/images/ovicloud-mark.png" alt="" width="52"></td>
    <td valign="middle"><strong>OVICLOUD NOTES</strong><br><sub>GESTION SCOLAIRE · BURKINA FASO · HORS LIGNE</sub></td>
    <td align="right" valign="middle"><a href="docs/GUIDES_OVICLOUD_FR.md">Tous les guides</a></td>
  </tr>
</table>

---

**Application web locale, hors ligne et portable de gestion et de calcul des notes scolaires pour les écoles primaires du Burkina Faso.**

Le nom commercial est désormais **OviCloud Notes**. Les chemins, identifiants de licence, dépôt technique et noms de fichiers historiques `YelenNotes.exe` / `YELEN-NOTES` restent inchangés pour préserver la compatibilité des installations existantes. La version **v1.8.68** corrige l’impression de l’état par statut d’élève : les repères de couleur sont préservés et les textes imprimés sont plus lisibles. L’asset Windows signé `ovicloud-update-v1.8.68.zip`, une fois publié, met à jour une installation existante compatible; vérifiez sa signature dans l’application et effectuez une sauvegarde vérifiée avant l’installation. Ce n’est pas un installeur vierge. Pour une première installation chez une école, suivez le [guide de déploiement](docs/GUIDE_INSTALLATION_DEPLOIEMENT_FR.md); pour les détails du transfert et de sa portée, consultez le [guide du passeport scolaire](docs/FONCTION_PASSEPORT_SCOLAIRE_FR.md); pour la migration compatible des clés de licence, suivez la [procédure de rotation](docs/PROCEDURE_ROTATION_CLE_LICENCE_FR.md).

Conçue conformément au [Cahier des charges](docs/references/Cahier_des_charges_Yelen_Notes.md), à l'[Architecture technique](docs/references/Architecture_technique_Yelen_Notes.md) et au [Dossier de conception validé](docs/conception/01_modele_donnees_calculs_securite_maquettes.md).

---

## Caractéristiques principales

- **100 % hors ligne :** aucun CDN, aucune police distante, aucun service cloud requis. Bootstrap 5, JavaScript natif et polices TrueType (`DejaVuSans`) embarqués localement dans `resources/`.
- **Base de production 100 % vierge et paramétrable :** aucune règle pédagogique imposée d'office ; guide de démarrage en 5 étapes permettant à l'école de configurer ses années, périodes, barèmes, coefficients et grilles d'appréciations. Base de démonstration fictive fournie séparément (`--demo` -> `ecole_demo.db`).
- **Deux modes d'exploitation avec un seul exécutable :**
  - **Monoposte :** `http://127.0.0.1:5000` (un seul PC).
  - **Multiposte réseau local :** `http://<IP-SERVEUR>:5000` via le serveur HTTP **Waitress** et **SQLite en mode WAL** local au serveur (détection des conflits simultanés HTTP `409` sans perte silencieuse).
- **Démarrage Windows sans clic quotidien :** le lanceur Monoposte ou Multiposte ajoute un raccourci au dossier Démarrage de l'utilisateur courant sur le poste serveur. Au prochain login, le serveur démarre en arrière-plan sans ouvrir le navigateur. Le dernier mode lancé sélectionne le mode qui sera relancé (un seul mode à la fois); pour le Multiposte, le pare-feu privé doit être autorisé séparément.
- **Moteur mathématique exact (`decimal.Decimal`) :** conversions de barème explicites, distinction stricte entre note numérique (y compris `0`), absence (`ABS`), dispense (`DISP`) et note non saisie (jamais transformée en `0`), arrondi `ROUND_HALF_UP` paramétrable, gestion des ex æquo (`1er`/`1re`, `1er ex`/`1re ex`, `3e`), moyennes périodiques et annuelles.
- **États officiels imprimables (ReportLab PDF A4 & OpenPyXL Excel) :** relevés de notes, classements par ordre de mérite (périodiques et annuels), bulletins scolaires périodiques et annuels (individuels, par sélection ou classe entière) avec aperçu avant impression et historisation pluriannuelle de la direction et du titulariat. Depuis la v1.8.44, le bloc du signataire au post-primaire/secondaire réserve une zone manuscrite entre son titre et son nom.
- **Passeport scolaire sécurisé (v1.8.45) :** transfert interétablissements hors ligne, signé et chiffré, limité à l’identité minimale, aux inscriptions et aux résultats des années clôturées. L’établissement d’accueil vérifie séparément l’empreinte source, examine le contenu et accepte manuellement; l’historique reste en lecture seule et n’affecte pas les calculs locaux.
- **Statuts d’inscription obligatoires (v1.8.57) :** chaque nouvelle inscription doit avoir au moins un statut; les imports et passages d’année préservent cette exigence.
- **Impression de l’état par statut (v1.8.68) :** renforce les couleurs, les contrastes et la taille des caractères pour une fiche plus lisible sur papier.
- **État par statut d’élève (v1.8.67) :** explicite la part de l’effectif unique représentée par chaque statut, facilite la lecture des tableaux sur mobile et améliore la mise en page imprimée.
- **Notes de conduite (v1.8.66) :** barème par période, motifs de retenue et bonification configurables, validation par des personnes désignées, lien aux absences/retards, suivi du conseil de discipline et affichage des points sur les bulletins post-primaire/secondaire.
- **Présentation de l’état par statut (v1.8.65) :** ajoute une hiérarchie visuelle retravaillée, des cartes d’effectifs, des repères de lecture par classe et une synthèse annuelle, avec adaptation mobile et impression.
- **État par statut d’élève (v1.8.64) :** regroupe par année et classe les effectifs filles/garçons/total de chaque statut, avec synthèse annuelle, fiche imprimable et export Excel. Les inscriptions inactives sont exclues; un élève ayant plusieurs statuts est compté dans chacun d’eux, tandis que les effectifs uniques sont calculés à part.
- **Signature du reçu (v1.8.63) :** place lieu/date et bloc signataire juste sous le total, sans séparateur ni espace qui repousserait le signataire sur la page suivante.
- **Impression du reçu (v1.8.62) :** conserve la référence du reçu à droite de l’en-tête à l’impression, comme dans l’aperçu, pour préserver l’espace du contenu.
- **Lien titulaire-compte enseignant (v1.8.61) :** prend en charge les comptes enseignants primaire et secondaire du réseau, en plus du rôle enseignant classique, avec validation de compatibilité pour les titulaires de classe primaire.
- **Reçu de paiement (v1.8.60) :** lieu, date et bloc du signataire alignés à droite au bas du reçu A5 paysage; espace manuscrit réservé pour la signature.
- **Reçu de paiement (v1.8.59) :** affiche toutes les rubriques applicables avec leur statut; le solde global additionne seulement les restes dus. Mise en page optimisée pour le format A5 paysage.
- **Fiche des tranches de frais (v1.8.58) :** regroupe les tranches actives par niveau et affiche un total à payer par groupe sur la fiche imprimable.
- **Fiche des tranches de frais (v1.8.56) :** impression en format paysage des colonnes tranche, catégorie, niveau, montant et échéance initiale.
- **Rubriques de frais (v1.8.55) :** total à payer affiché en évidence pour chaque niveau, calculé en additionnant les tranches actives.
- **Emplois du temps (v1.8.54) :** le lien de navigation apparaît correctement pour le Super administrateur lorsque la fonctionnalité et la permission sont actives.
- **Certificat de scolarité (v1.8.53) :** pied de page avec la date, l’heure et le nom complet de l’utilisateur qui imprime, avec son identifiant en solution de repli.
- **Bulletins périodiques et annuels (v1.8.52) :** pied de page daté et horodaté avec le nom complet de l’utilisateur qui imprime, et son identifiant en solution de repli.
- **Fiche de relevé de notes (v1.8.51) :** N° d’ordre séquentiel de 1 au dernier élève sur la fiche et dans les exports PDF/Excel; les numéros d’inscription restent inchangés.
- **Reçu de paiement élève (v1.8.50) :** espace prévu pour la signature manuscrite et attribution de l’impression au nom de l’utilisateur connecté.
- **Recherche des paiements élève (v1.8.49) :** filtre rapidement la liste des élèves inscrits par nom, matricule, classe ou numéro d’ordre.
- **Matricules compacts (v1.8.48) :** les nouveaux dossiers reçoivent un identifiant court au format année-séquence (`E26-001`); les matricules existants restent inchangés.
- **Portée du transfert par cycle (v1.8.47) :** l’établissement peut associer un compte utilisateur à chaque responsable de cycle; les exports et classes de destination à l’import sont limités à ses cycles actifs, en plus des permissions RBAC habituelles.
- **Assistant de remédiation (licence Multiposte Réseau) :** repères explicites basés sur les seuils de notes, ressources locales concordantes, fiche A4 imprimable et simulateur hypothétique par matière; le contexte facultatif des absences/retards respecte les droits et les dates, sans déclencher de repère ni inférer de cause.
- **Planification multigrade hebdomadaire :** proposition de canevas lundi-vendredi fondée sur les notes accessibles et les thèmes saisis, sans identité ni score individuel, et sans enregistrement automatique.
- **Fiche de suivi familial :** synthèse imprimable par période, accessible selon le rattachement et les permissions du parent; aucun envoi SMS automatique.
- **Test isolé de restauration :** restauration SQLite jetable et contrôles d’intégrité dans un bac à sable; pour PostgreSQL, inspection de snapshot uniquement, sans prétendre à une restauration PostgreSQL réelle.
- **Carnet de visites pédagogiques :** comptes rendus partagés par classe, actions convenues et suivi audité, avec des permissions alignées sur le périmètre de classe; aucune donnée individuelle d’élève ni notation du personnel.
- **Résumé vocal des bulletins :** narration française locale et message parlé facultatif enregistré par l’enseignant; le navigateur assemble et télécharge le WAV sans envoyer ni archiver l’enregistrement.
- **Évaluations papier par photo :** lecture optique locale des grilles QCM avec correction et confirmation humaines obligatoires avant tout enregistrement; les photos de feuilles ne sont pas conservées.
- **Navigation OviCloud (v1.8.46) :** menu latéral responsive réorganisé autour des tâches scolaires, pédagogiques et des résultats; réduction sur ordinateur et panneau mobile; les rubriques restent filtrées selon les permissions et la licence.
- **Couverture du programme (licence Multiposte Réseau) :** suivi hors ligne des notions par année, classe et matière, avec états « non abordée », « abordée » et « à reprendre », réservé aux classes accessibles et sans classement des enseignants.
- **Sécurité et fiabilité :** RBAC contrôlé côté serveur (`ADMIN`, `DIRECTEUR`, `ENSEIGNANT`, `CONSULTATION`), hachage `scrypt`, protection CSRF (formulaires & AJAX), verrouillage anti-force brute, expiration d'inactivité, journaux d'audit (`audit_logs`), sauvegardes SQLite à chaud vérifiées (`sqlite3.backup()` + `PRAGMA integrity_check` + `SHA-256`) et restauration sécurisée.
- **Suspension temporaire d'établissement :** le Super administrateur peut suspendre les accès jusqu'à une date avec motif audité; les sessions et nouvelles connexions des utilisateurs concernés sont bloquées, l'accès des autres périmètres autorisés est maintenu et la suspension expire automatiquement.
- **Matrice RBAC plus lisible :** les en-têtes d'action restent visibles au défilement vertical et la colonne des modules reste fixe au défilement horizontal pour faciliter le réglage des permissions.
- **Permissions de notes plus granulaires :** l'impression des fiches vierges peut être autorisée séparément de la consultation et de la saisie des notes, avec contrôle du bouton et de la route côté serveur.
- **Mises à jour applicatives :** le rôle Directeur peut vérifier les versions officielles et installer les paquets signés, avec permissions RBAC distinctes et contrôle de licence; l’Administrateur d’établissement ne reçoit pas ces droits par défaut.
- **Santé du serveur (v1.8.41) :** le tableau de bord autorisé présente le mode, le port, la durée d’activité, l’état de licence au démarrage, les sauvegardes automatiques et le diagnostic prudent de l’autodémarrage Windows.
- **Assistant de reprise (v1.8.42) :** contrôles en lecture seule de la base active et de la dernière archive, plus des étapes prudentes; aucune sauvegarde, restauration ou modification n’est déclenchée automatiquement.
- **Titulaires par cycle (v1.8.40) :** les titulaires liés à des comptes enseignants et affectés à des classes signent les documents du primaire; plusieurs titulaires peuvent signer pour une classe. Les classes post-primaires et secondaires n’ont pas de titulaire de classe.
- **Rotation compatible des clés de licence (v1.8.39) :** la mise à jour signée fournit la nouvelle clé publique et le mécanisme de transition des licences historiques. L’installation de la mise à jour ne provisionne pas automatiquement la clé privée du Super Admin; consultez la [procédure de rotation](docs/PROCEDURE_ROTATION_CLE_LICENCE_FR.md) et migrez chaque poste client concerné avant de reprendre les émissions.
- **Baux de licence opt-in :** renouvellement HTTPS occasionnel ou échange hors ligne par fichiers signés; aucune connexion permanente n'est requise. L'autorité n'est pas hébergée par la release et le mode reste désactivé par défaut. La clé privée historique suivie dans le dépôt public est compromise et ne doit jamais signer de licences ou de baux. Ne désactivez pas les installations existantes. Les options gratuites sont expliquées dans le [guide d'hébergement sans frais](docs/HEBERGEMENT_AUTORITE_LICENCE_SANS_FRAIS_FR.md).

---

## Organisation du dépôt

```text
YelenNotes/
├── run.py                          # Point d'entrée Waitress & utilitaires CLI
├── requirements.txt                # Dépendances Python avec versions figées
├── requirements-build.txt          # Dépendances incluant PyInstaller pour compilation Windows
├── VERSION.txt                     # Version applicative
├── README.txt                      # Lisez-moi destiné au dossier portable Windows
├── config/
│   └── yelen_notes.example.ini     # Modèle de configuration monoposte/multiposte/stockage
├── resources/                      # Templates Jinja2, Bootstrap 5 local, CSS, JS, polices TTF
├── yelen_notes/                    # Code source modulaire (models, security, services, blueprints)
├── migrations/                     # Migrations de schéma Flask-Migrate / Alembic
├── packaging/                      # Spécification PyInstaller ONEDIR et scripts Windows (.bat)
├── tests/                          # Suite de tests automatisés pytest
└── docs/                           # Références, dossier de conception et guides en français
```

---

## Lancement en développement / évaluation

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt

# 1. Démarrer en mode monoposte sur base vierge (http://127.0.0.1:5000)
.venv/bin/python run.py --mode monoposte

# 2. Démarrer en mode multiposte réseau local (http://0.0.0.0:5000)
.venv/bin/python run.py --mode multiposte

# 3. Démarrer sur la base de démonstration fictive séparée (ecole_demo.db)
.venv/bin/python run.py --demo

# 4. Vérifier l'intégrité SQLite ou récupérer le compte administrateur
.venv/bin/python run.py --check-db
.venv/bin/python run.py --reset-admin admin
```

---

## Exécution des tests automatisés

```bash
.venv/bin/pytest -v
```

---

## Compilation et lancement 1-clic sous Windows 10/11 (Installation 100 % automatique)

Les scripts de lancement, de compilation et de préparation client sont fournis à la racine du dépôt. Les deux premiers détectent ou installent automatiquement Python 64 bits, créent l'environnement virtuel et installent les bibliothèques manquantes :

- **`1_Installer_et_Lancer_Directement.bat`** : installe automatiquement tout ce qui manque et ouvre immédiatement OviCloud Notes dans votre navigateur.
- **`2_Compiler_Dossier_Portable_EXE.bat`** *(ou `packaging/build_windows_portable.bat`)* : installe automatiquement ce qui manque et produit le dossier autonome **`dist/YELEN-NOTES/`** (`YelenNotes.exe`). Pour un déploiement dédié à une école cliente, copiez le dossier entier sur son PC; après activation par licence `.ylic`, il fonctionne sans Python ni Internet.
- **`3_Generer_Kit_Client_Ecole.bat`** : depuis l’édition Super Admin de déploiement, produit `dist/YelenNotes-Client-Ecole.zip`, un kit source alternatif au dossier compilé. Il est destiné aux postes clients, n’inclut pas la clé privée Super Admin et nécessite Python/dépendances pour son premier démarrage.

Pour une installation multiposte centralisée, installez le programme uniquement sur le serveur : les autres PC utilisent un navigateur et n’ont pas besoin de ces paquets.

---

## Documentation complète en français

- [Bibliothèque de tous les guides OviCloud](docs/GUIDES_OVICLOUD_FR.md)
- [Télécharger le volume PDF des guides — archive v1.8.44](docs/downloads/OviCloud_Guides_Complets_v1.8.44_FR.pdf)
- [Télécharger les sources Markdown des guides v1.8.45 (archive)](docs/downloads/OviCloud_Guides_v1.8.45_FR.zip)
- [Notes de version v1.8.46](docs/NOTES_DE_VERSION_1.8.46_FR.txt)
- [Notes de version v1.8.47](docs/NOTES_DE_VERSION_1.8.47_FR.txt)
- [Notes de version v1.8.48](docs/NOTES_DE_VERSION_1.8.48_FR.txt)
- [Notes de version v1.8.49](docs/NOTES_DE_VERSION_1.8.49_FR.txt)
- [Notes de version v1.8.50](docs/NOTES_DE_VERSION_1.8.50_FR.txt)
- [Notes de version v1.8.51](docs/NOTES_DE_VERSION_1.8.51_FR.txt)
- [Notes de version v1.8.52](docs/NOTES_DE_VERSION_1.8.52_FR.txt)
- [Notes de version v1.8.53](docs/NOTES_DE_VERSION_1.8.53_FR.txt)
- [Notes de version v1.8.68](docs/NOTES_DE_VERSION_1.8.68_FR.txt)
- [Notes de version v1.8.67](docs/NOTES_DE_VERSION_1.8.67_FR.txt)
- [Notes de version v1.8.66](docs/NOTES_DE_VERSION_1.8.66_FR.txt)
- [Notes de conduite](docs/FONCTION_NOTES_CONDUITE_FR.md)
- [Notes de version v1.8.65](docs/NOTES_DE_VERSION_1.8.65_FR.txt)
- [Notes de version v1.8.64](docs/NOTES_DE_VERSION_1.8.64_FR.txt)
- [Notes de version v1.8.63](docs/NOTES_DE_VERSION_1.8.63_FR.txt)
- [Notes de version v1.8.62](docs/NOTES_DE_VERSION_1.8.62_FR.txt)
- [Notes de version v1.8.61](docs/NOTES_DE_VERSION_1.8.61_FR.txt)
- [Notes de version v1.8.60](docs/NOTES_DE_VERSION_1.8.60_FR.txt)
- [Notes de version v1.8.59](docs/NOTES_DE_VERSION_1.8.59_FR.txt)
- [Notes de version v1.8.58](docs/NOTES_DE_VERSION_1.8.58_FR.txt)
- [Notes de version v1.8.57](docs/NOTES_DE_VERSION_1.8.57_FR.txt)
- [Notes de version v1.8.56](docs/NOTES_DE_VERSION_1.8.56_FR.txt)
- [Notes de version v1.8.55](docs/NOTES_DE_VERSION_1.8.55_FR.txt)
- [Notes de version v1.8.54](docs/NOTES_DE_VERSION_1.8.54_FR.txt)
- [Guide utilisateur](docs/GUIDE_UTILISATEUR_FR.md)
- [Passeport scolaire sécurisé — transfert interétablissements](docs/FONCTION_PASSEPORT_SCOLAIRE_FR.md)
- [Guide d'installation et de déploiement monoposte / multiposte](docs/GUIDE_INSTALLATION_DEPLOIEMENT_FR.md)
- [Assistant de remédiation hors ligne](docs/FONCTION_ASSISTANT_REMEDIATION_HORS_LIGNE_FR.md)
- [Évaluations papier par photo — fonctionnement et validation](docs/FONCTION_SAISIE_EVALUATIONS_PHOTO_FR.md)
- [Bibliothèque pédagogique hors ligne](docs/FONCTION_BIBLIOTHEQUE_PEDAGOGIQUE_FR.md)
- [Couverture du programme](docs/FONCTION_COUVERTURE_PROGRAMME_FR.md)
- [Planificateur multigrade](docs/FONCTION_PLANIFICATEUR_MULTIGRADE_FR.md)
- [Communication familiale en faible réseau](docs/FONCTION_COMMUNICATION_FAMILLES_FAIBLE_RESEAU_FR.md)
- [Bulletins vérifiables hors ligne](docs/FONCTION_BULLETIN_VERIFIABLE_FR.md)
- [Résumés vocaux des bulletins](docs/FONCTION_BULLETIN_VOCAL_FR.md)
- [Procédure de sauvegarde, restauration, récupération admin et mise à jour](docs/PROCEDURE_SAUVEGARDE_MISE_A_JOUR_FR.md)
- [Publication et déploiement des paquets signés](docs/PROCEDURE_PUBLICATION_MISES_A_JOUR_FR.md)
- [Signature des mises à jour — responsables de publication](docs/PROCEDURE_SIGNATURE_MISES_A_JOUR_FR.md)
- [Dossier de conception et règles de calcul validées](docs/conception/01_modele_donnees_calculs_securite_maquettes.md)
