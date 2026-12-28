# Passeport scolaire sécurisé — transfert interétablissements hors ligne

## Objet

Le passeport scolaire permet à un établissement de transmettre à un autre établissement un dossier scolaire minimal lorsque l’élève change d’école. Il fonctionne sans connexion entre les écoles : le paquet est remis sur un support ou par un canal de fichiers, puis examiné localement par l’établissement d’accueil.

La fonction couvre les cycles standards et les cycles personnalisés configurés dans chaque établissement. Les classes, niveaux et intitulés n’ont pas besoin d’être identiques entre l’école de départ et l’école d’accueil.

## Données incluses et exclusions

Le paquet contient uniquement :

- l’identité minimale : nom, prénoms, sexe, date de naissance et matricule de l’établissement source;
- les années scolaires clôturées de l’établissement source, avec le cycle, le niveau et la classe tels qu’ils étaient enregistrés;
- les décisions annuelles disponibles et les résultats de périodes clôturées, avec matière, statut, note et barème;
- l’identité de l’établissement source, une référence de transfert et l’attestation de l’autorisation déclarée au moment de l’export.

Il exclut les noms et contacts des parents, les contacts d’urgence, les photos, les absences, les paiements, les observations privées et les notes non validées. Les données des années ou périodes encore ouvertes ne sont pas exportées.

La case de confirmation d’autorisation est une trace de la déclaration du personnel; elle ne remplace pas le consentement, les pièces ou les démarches exigés par les règles applicables à l’établissement.

## Permissions et portée par cycle

L’export et l’import requièrent des permissions distinctes : `students.transfer.export` pour créer un passeport et `students.transfer.import` pour accepter un passeport et créer l’inscription d’accueil. Les permissions habituelles des rôles et les restrictions de licence restent applicables.

Dans **Administration scolaire → Établissement & Logo**, l’administrateur autorisé peut associer un compte utilisateur au responsable de chaque cycle actif. Cette association ne donne pas la permission de transfert : elle restreint côté serveur l’export aux inscriptions de ces cycles et l’import aux classes de destination de ces cycles. Les accès directs aux routes sont soumis aux mêmes limites. Un compte sans association de cycle conserve son périmètre normal déterminé par ses permissions et ses autres rattachements.

## Préparer l’export à l’établissement de départ

1. Vérifiez que le dossier et l’inscription de l’élève sont dans le bon établissement et que le transfert est autorisé.
2. Ouvrez **Scolarité & Élèves → Passeport scolaire · transfert**, puis choisissez l’élève et son inscription active.
3. Confirmez l’autorisation familiale ou administrative requise.
4. Choisissez une phrase secrète d’au moins 12 caractères et confirmez-la. Transmettez le fichier, la phrase secrète et l’empreinte de clé par des moyens séparés; ne les réunissez pas dans le même courriel ou message.
5. Téléchargez le fichier `.ovt` et communiquez l’empreinte de l’établissement source par un canal de confiance distinct. Le dossier de l’élève et ses inscriptions restent conservés dans l’établissement de départ : l’export ne les supprime ni ne les désactive.

Le paquet est limité à 2 Mio. Il est chiffré par AES-256-GCM avec une clé dérivée par Scrypt et signé par une clé Ed25519 propre à l’installation source. L’empreinte SHA-256 de la clé publique permet à l’école d’accueil de vérifier cette identité par un canal distinct. La signature confirme l’intégrité et l’origine cryptographique, mais ne prouve pas à elle seule l’identité civile de la personne ayant remis le fichier.

## Vérifier puis accepter à l’établissement d’accueil

1. Ouvrez **Scolarité & Élèves → Passeport scolaire · transfert** et sélectionnez le fichier `.ovt` reçu.
2. Saisissez l’empreinte fournie séparément et la phrase secrète reçue par un canal distinct. Le serveur ne conserve pas le fichier importé.
3. Contrôlez le résultat de la vérification cryptographique, l’établissement source, l’identité de l’élève et le parcours affiché. Si l’empreinte, l’identité, la signature ou le déchiffrement ne correspondent pas, n’acceptez pas le dossier; demandez une vérification à l’école source.
4. Choisissez une classe active d’une année ouverte parmi les classes locales autorisées, pas selon l’égalité des cycles, niveaux ou noms de classe transmis. Pour un compte associé à un responsable de cycle, seules les classes des cycles actifs attribués sont proposées et acceptées.
5. Après examen humain, cochez la confirmation et acceptez l’importation. Cette étape crée un dossier et un matricule propres à l’établissement d’accueil ainsi qu’une inscription locale.

L’historique transféré est conservé en lecture seule dans une archive rattachée à l’élève. Il ne devient pas une note locale, ne modifie pas les moyennes ou les classements et ne remplace pas les inscriptions locales. Un matricule source n’est jamais réutilisé comme matricule d’accueil. Si une identité locale identique est déjà détectée, l’import s’arrête pour permettre une vérification manuelle; aucune fusion automatique n’est effectuée.

## Traçabilité et protection des clés

Les opérations d’export et d’import sont inscrites dans le journal d’audit. L’historique d’import mémorise l’établissement source, son empreinte vérifiée, la référence et l’empreinte du paquet, la date et le compte ayant effectué l’opération.

La clé privée de signature de chaque installation source se trouve dans son dossier de données, sous `keys/`. Le système restreint les permissions du dossier et refuse de créer la clé si cette protection échoue. Protégez ce dossier comme une donnée de sécurité et conservez-en une sauvegarde contrôlée avec l’identité de l’établissement. Ne copiez jamais la clé privée de l’école source vers les écoles destinataires et ne la joignez pas au passeport. La perte de la clé peut provoquer une nouvelle empreinte lors d’une création ultérieure; communiquez alors la nouvelle empreinte par un canal de confiance. Les anciens paquets gardent leur clé publique et leur empreinte incorporées et peuvent toujours être vérifiés avec l’empreinte originale.

Une sauvegarde de base de données ordinaire ne doit pas être considérée comme contenant cette clé. Sauvegardez et restaurez séparément le dossier de clés selon les procédures de sécurité de l’établissement, sans l’exposer dans un partage non protégé.

## Limites et conduite à tenir

- Ce mécanisme facilite un transfert administratif; il ne décide pas de l’admission, du placement pédagogique ou de l’équivalence entre cycles.
- Il ne synchronise pas les dossiers entre établissements et ne met pas à jour un paquet déjà transmis.
- Vérifiez l’identité par vos procédures habituelles; le chiffrement et la signature ne remplacent pas ce contrôle humain.
- Si un paquet est perdu, compromis ou remis à la mauvaise école, appliquez la procédure locale de signalement et demandez à l’établissement source de préparer un nouveau paquet avec une nouvelle phrase secrète.
- L’archive transférée reste soumise aux règles de conservation, d’accès et de protection des données de l’établissement d’accueil.
