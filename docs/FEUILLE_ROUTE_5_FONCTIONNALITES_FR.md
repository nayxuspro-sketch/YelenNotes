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

**État :** développé et génération audio confirmée fonctionnelle par l’utilisateur. Le résumé et son texte modifiable sont disponibles; narration française locale hors ligne. L’ajout d’un message en langue locale reste une évolution ultérieure, non incluse dans le périmètre déjà livré. Le paquet applicatif Windows signé reste à produire selon la procédure de publication; les ZIP source hors ligne ne sont pas importables comme mise à jour client.

## 4. Bulletin vérifiable hors ligne par QR code

Chaque bulletin reçoit une signature numérique et un QR code. Un vérificateur local permet à l’école ou à la CEB de confirmer qu’il est authentique, même sans Internet, et de détecter une modification du document.

**État :** développement en cours sur la branche active. Les bulletins périodiques et annuels sont signés par page avec une clé Ed25519 propre à l’école; chaque page reçoit un QR vérifiable hors ligne dans l’application ou avec l’outil local. La CEB doit approuver la clé publique par un canal indépendant. Tests automatisés réussis; le build Windows, les ACL/DPAPI réels et la recette papier/CEB restent à valider avant de déclarer la fonctionnalité livrée.

## 5. Communication familiale adaptée au faible réseau

Prépare des messages SMS courts sur les résultats ou absences, les garde en file d’attente hors ligne et les envoie quand un téléphone ou un modem est disponible. La famille doit choisir les messages reçus; les SMS évitent les détails sensibles.

**État :** intégration SMSGate Local Server développée et couverte par les tests automatisés. L’utilisateur confirme que sa configuration PC–téléphone via SMSGate fonctionne et qu’un SMS réel a été envoyé puis reçu. Cela valide son montage testé, pas d’autres modèles, SIM, opérateurs ou modes de liaison. Les parents choisissent dans leur espace les alertes de bulletin disponible et/ou d’absence; le personnel peut consigner hors ligne un choix recueilli auprès de la famille. Les messages sont conservés dans une file locale, prévisualisés et envoyés uniquement après confirmation manuelle. L’avis d’absence ne contient que le prénom et la date; l’avis de résultats indique uniquement que le bulletin est disponible, sans note, moyenne ni appréciation. SMSGate Android est appelé par son API REST sur réseau local, sans cloud ni retry automatique. Voir `docs/FONCTION_COMMUNICATION_FAMILLES_FAIBLE_RESEAU_FR.md` pour la configuration et les limites.

## Éléments restant à développer

Selon la correction de l’utilisateur, seuls les éléments **4. Bulletin vérifiable hors ligne par QR code** et **5. Communication familiale adaptée au faible réseau** restent à développer. Les éléments 1 et 2 sont considérés comme déjà réalisés; le bulletin vocal (#3) est développé et sa génération audio a été confirmée fonctionnelle sur Windows par l’utilisateur. Aucune autre fonctionnalité ne doit être ajoutée à cette feuille de route sans accord.
