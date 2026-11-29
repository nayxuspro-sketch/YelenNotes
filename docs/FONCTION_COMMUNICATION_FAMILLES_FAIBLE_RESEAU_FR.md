# Communication familiale adaptée au faible réseau — OviCloud Notes

## Périmètre de cette première étape

Cette version prépare les consentements et une file locale d'aperçus SMS. Elle ne contacte aucun serveur et **n'envoie pas encore de SMS** : le téléphone connecté n'est pas identifié et l'interface Windows de transmission n'est donc pas activée. Aucun modem ou téléphone n'est simulé comme opérationnel.

Le comportement retenu est le suivant :

- chaque parent choisit les catégories de messages dans son espace; le personnel peut aussi consigner localement un choix recueilli hors ligne auprès de la famille;
- les deux choix sont indépendants : disponibilité d'un bulletin, et signalement d'une absence;
- le consentement est désactivé par défaut; un numéro au format international est requis pour activer l'une des options;
- l'émission d'un bulletin prépare seulement une notification de disponibilité; l'enregistrement d'une absence prépare seulement un avis d'absence;
- l'opérateur prévisualisera les messages avant tout envoi futur. Dans cette étape, il peut examiner et annuler les aperçus, mais aucun bouton d'envoi n'est proposé;
- une même notification événementielle n'est préparée qu'une seule fois par destinataire, même si le PDF est régénéré;
- le retrait du consentement ou le changement de numéro annule les messages qui attendaient encore une vérification.

## Contenu court et précautions

- Bulletin : « Ecole : bulletin de Awa disponible au secretariat. » Aucun résultat chiffré ni appréciation n'est transmis.
- Absence : « Ecole : absence de Awa le 25/11. Contactez le secretariat. » Le motif, les notes internes et le statut de justification sont exclus.
- Le destinataire peut être un parent relié à plusieurs enfants; la préférence et le numéro sont donc enregistrés pour chaque rattachement parent-enfant.
- Les numéros et le texte des aperçus sont conservés dans la base locale SQLite tant qu'ils sont en attente. Lors d'une annulation ou d'un retrait/changement de consentement, le contenu et le numéro sont effacés de la ligne de file; la référence d'événement et l'état d'annulation sont gardés pour éviter les doublons. Ces données relèvent de la vie privée : limitez les permissions, protégez le poste et les sauvegardes et n'exportez pas la file sans motif.
- Les journaux d'audit enregistrent les actions et les choix par catégorie, mais ne recopient ni le numéro ni le texte du SMS.

## Utilisation

### Le parent choisit ses alertes

Dans **Espace Parent / Tuteur**, le parent saisit un numéro international (par exemple `+22670123456`), coche uniquement les alertes souhaitées et enregistre. Décocher les deux options retire le consentement et annule les aperçus encore en attente.

### L'école consigne un choix recueilli hors ligne

Un utilisateur autorisé à modifier les comptes ouvre **Administration & Sécurité → Communication familles**. Il enregistre le numéro international et les catégories choisies par la famille. Cette saisie doit correspondre au choix réellement recueilli par l'école; elle ne vaut pas consentement implicite.

### L'opérateur vérifie les aperçus

La même page présente le destinataire, le type d'avis, le texte minimal et la date de création. L'opérateur peut annuler une ligne. Les états sont locaux; la mention « Envoi matériel non configuré » rappelle qu'aucun SMS n'a été envoyé.

## Déclenchement et doublons

Un nouvel événement de type `ABSENCE` prépare un avis pour les seuls parents actifs rattachés à l'élève qui ont opté pour les absences et fourni un numéro. Les événements `RETARD` et les autres types ne déclenchent pas de SMS dans cette version.

La génération d'un bulletin périodique ou annuel prépare une notification de disponibilité pour les seuls parents qui ont opté pour les résultats. Le message ne donne aucun chiffre. Une référence stable d'événement empêche de créer des doublons pour le même élève, la même période et le même destinataire.

## Étape restant à valider avant l'envoi réel

Identifier le téléphone exact et la liaison Windows réellement disponible (USB, Bluetooth/COM ou interface dédiée), puis tester hors ligne la détection, l'envoi, les accusés, les erreurs réseau/SIM, les délais, les reprises sans doublons, les caractères français et le comportement lorsque le téléphone est débranché. L'envoi restera désactivé tant qu'un chemin matériel précis n'aura pas été choisi et testé sur Windows. Cette étape ne permet pas d'affirmer qu'un téléphone Android quelconque expose une interface SMS pilotable.
