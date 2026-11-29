# Feuille de route — cinq fonctionnalités OviCloud Notes

Cette liste est la référence fournie par l’utilisateur pour les prochaines fonctionnalités. Conserver les intitulés, descriptions et principes de conception ci-dessous; ne pas ajouter une sixième fonctionnalité ni modifier le périmètre sans accord de l’utilisateur.

## 1. Radar de progression explicable

Montre l’évolution de chaque élève par compétence — lecture, calcul, dictée — et signale les décrochages à partir de règles compréhensibles, pas d’un score opaque. Le suivi compare d’abord l’élève à sa propre progression, plutôt que de le classer publiquement.

**État :** non développé. La proposition récente de tableau de suivi des élèves à accompagner se rattache à cette fonctionnalité, mais doit suivre la définition ci-dessus : suivi explicable par compétence et comparaison à la progression individuelle.

## 2. Plans de remédiation prêts à imprimer

À partir des difficultés observées, suggère des exercices courts liés au programme et répartis sur la semaine. L’enseignant choisit ou modifie le plan; tout fonctionne sans connexion ni génération automatique non contrôlée.

**État :** non développé.

## 3. Bulletin vocal accessible aux familles

Produit un résumé audio du bulletin, accompagné d’un texte simple. On pourrait commencer avec une narration française hors ligne, puis permettre aux enseignants d’ajouter un court message en langue locale. Utile aux parents qui lisent peu ou préfèrent écouter.

**État :** développé et génération audio confirmée fonctionnelle par l’utilisateur. Le résumé et son texte modifiable sont disponibles; narration française locale hors ligne. L’ajout d’un message en langue locale reste une évolution ultérieure, non incluse dans le périmètre déjà livré. Le paquet applicatif Windows signé reste à produire selon la procédure de publication; les ZIP source hors ligne ne sont pas importables comme mise à jour client.

## 4. Bulletin vérifiable hors ligne par QR code

Chaque bulletin reçoit une signature numérique et un QR code. Un vérificateur local permet à l’école ou à la CEB de confirmer qu’il est authentique, même sans Internet, et de détecter une modification du document.

**État :** non développé.

## 5. Communication familiale adaptée au faible réseau

Prépare des messages SMS courts sur les résultats ou absences, les garde en file d’attente hors ligne et les envoie quand un téléphone ou un modem est disponible. La famille doit choisir les messages reçus; les SMS évitent les détails sensibles.

**État :** non développé.

## Ordre de travail

La fonctionnalité discutée comme prochaine étape est le **Radar de progression explicable (#1)**. Avant implémentation, préciser avec l’utilisateur les compétences suivies, les règles de détection transparentes et la façon de choisir les évaluations comparables. Les seuils et signaux doivent être paramétrables ou validés par l’équipe pédagogique; aucun classement public ni score opaque ne doit être introduit.
