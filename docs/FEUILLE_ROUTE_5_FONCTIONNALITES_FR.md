# Feuille de route — cinq fonctionnalités OviCloud Notes

Cette liste est la référence fournie par l’utilisateur pour les prochaines fonctionnalités. Conserver les intitulés, descriptions et principes de conception ci-dessous; ne pas ajouter une sixième fonctionnalité ni modifier le périmètre sans accord de l’utilisateur.

## 1. Radar de progression explicable

Montre l’évolution de chaque élève par compétence — lecture, calcul, dictée — et signale les décrochages à partir de règles compréhensibles, pas d’un score opaque. Le suivi compare d’abord l’élève à sa propre progression, plutôt que de le classer publiquement.

**État :** déjà développé, selon la correction de l’utilisateur. La proposition récente de tableau de suivi des élèves à accompagner décrit cette fonctionnalité et ne constitue pas un sixième élément de la feuille de route.

## 2. Plans de remédiation prêts à imprimer

À partir des difficultés observées, suggère des exercices courts liés au programme et répartis sur la semaine. L’enseignant choisit ou modifie le plan; tout fonctionne sans connexion ni génération automatique non contrôlée.

**État :** déjà développé, selon la correction de l’utilisateur.

## 3. Bulletin vocal accessible aux familles

Produit un résumé audio du bulletin, accompagné d’un texte simple. On pourrait commencer avec une narration française hors ligne, puis permettre aux enseignants d’ajouter un court message en langue locale. Utile aux parents qui lisent peu ou préfèrent écouter.

**État :** résumé modifiable et narration française locale hors ligne publiés dans OviCloud Notes v1.8.33; la release v1.8.34 ajoute un court message parlé par l’enseignant dans la langue de son choix (ou la sélection d’un fichier audio existant). Le navigateur l’ajoute localement au résumé sans envoyer ni archiver l’enregistrement. La génération Windows signée a été validée; une vérification des formats et appareils de l’établissement reste recommandée.

## 4. Bulletin vérifiable hors ligne par QR code

Chaque bulletin reçoit une signature numérique et un QR code. Un vérificateur local permet à l’école ou à la CEB de confirmer qu’il est authentique, même sans Internet, et de détecter une modification du document.

**État :** MVP livré dans la version publiée courante. Les bulletins périodiques et annuels sont signés par page avec une clé Ed25519 propre à l’école; chaque page reçoit un QR vérifiable hors ligne dans l’application ou avec l’outil local. L’utilisateur confirme que l’impression des bulletins sur papier est validée. La validation de la clé publique par la CEB via un canal indépendant reste une vérification propre à chaque établissement.

## 5. Communication familiale adaptée au faible réseau

Prépare des messages SMS courts sur les résultats ou absences, les garde en file d’attente hors ligne et les envoie quand un téléphone ou un modem est disponible. La famille doit choisir les messages reçus; les SMS évitent les détails sensibles.

**État :** intégration SMSGate Local Server livrée dans la version publiée courante et couverte par les tests automatisés. L’utilisateur confirme que la configuration réelle SMSGate de chaque établissement a été vérifiée. Ces vérifications valent pour les configurations essayées; elles ne garantissent pas d’autres appareils, SIM, opérateurs ni changements de matériel ou de paramètres. Les parents choisissent dans leur espace les alertes de bulletin disponible et/ou d’absence; le personnel peut consigner hors ligne un choix recueilli auprès de la famille. Les messages sont conservés dans une file locale, prévisualisés et envoyés uniquement après confirmation manuelle. L’avis d’absence ne contient que le prénom et la date; l’avis de résultats indique uniquement que le bulletin est disponible, sans note, moyenne ni appréciation. SMSGate Android est appelé par son API REST sur réseau local, sans cloud ni retry automatique. Voir `docs/FONCTION_COMMUNICATION_FAMILLES_FAIBLE_RESEAU_FR.md` pour la configuration et les limites.

## État de la feuille de route

Les cinq fonctionnalités sont développées à un niveau MVP ou supérieur. L’utilisateur confirme la validation sur papier des bulletins et la vérification de la configuration SMSGate réelle de chaque établissement. Les éventuelles vérifications de clé publique par la CEB et les essais liés à d’autres appareils restent propres à chaque établissement; les tests automatisés ne les remplacent pas. L’ajout d’un message parlé local au bulletin vocal prolonge l’élément **3** et ne crée pas une sixième fonctionnalité. Conserver les cinq intitulés et ne pas élargir le périmètre sans accord de l’utilisateur.
