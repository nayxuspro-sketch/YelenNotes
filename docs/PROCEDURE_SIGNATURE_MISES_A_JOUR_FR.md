# Procédure de signature des mises à jour — OviCloud Notes

Cette procédure est destinée au **Super Admin**, responsable de la publication et de la garde hors ligne de la clé. La signature de mise à jour est indépendante des clés de licence et d’édition Super Admin. **Ne réutilisez jamais `yelen_deployment_edition.json` ni `yelen_publisher_pub.json`.**

## État de compatibilité

Les installations source acceptent uniquement une enveloppe signée Ed25519. Les builds Windows ONEDIR récents préparent le même paquet signé, en ligne ou depuis un import manuel, puis lancent un helper PowerShell pour la bascule, le redémarrage et le contrôle de santé. La création automatisée du payload ONEDIR et de l'asset commun est décrite dans [Publication et déploiement](PROCEDURE_PUBLICATION_MISES_A_JOUR_FR.md). La v1.5.0 ne contient pas le helper : un remplacement manuel initial du dossier programme est requis, en conservant `config/` et le dossier de données. Une mise à jour logicielle normale ne demande aucune réémission de licence; la configuration locale est préservée par le helper. Une recette Windows réelle doit néanmoins vérifier import manuel et en ligne, conservation de licence et rollback avant diffusion générale. La clé publique `config/ovicloud_update_pub.pem` doit être provisionnée à l'avance par un canal de confiance.

Ne créez pas une paire différente pour chaque école. Le Super Admin responsable de la publication crée une seule clé dédiée, enregistre et vérifie son empreinte, protège la clé privée hors ligne et distribue uniquement la clé publique à l’avance, par un canal indépendant de GitHub. La clé publique locale n’est pas téléchargée depuis la release au moment de la mise à jour : cela annulerait le bénéfice de l’authentification.

## 1. Générer et protéger la clé (une seule fois)

Depuis une copie de travail contrôlée, dans un terminal à la racine du dépôt :

```powershell
python tools/generate_update_signing_key.py --private-out "D:\CoffreHorsLigne\ovicloud-update-ed25519.pem"
```

Le programme demande une phrase secrète d’au moins 16 caractères et l’enregistre chiffrée avec la clé privée. La sortie publique `config/ovicloud_update_pub.pem` est destinée à être distribuée; **la clé privée ne doit jamais se trouver dans le dépôt, le kit client, le serveur web ou une release**. Conservez une copie de secours chiffrée sur un support sécurisé et la phrase secrète séparément. Publiez et confirmez l’identifiant `OVC-UPD-…` imprimé par l’outil avec les administrateurs, par un canal authentifié différent de GitHub.

**Si tu n’as que l’installation v1.5.0 et aucun dossier source**, utilise l’outil autonome `tools/provision_update_key_windows.py` fourni séparément du programme installé. Avec Python 3.12 et `cryptography==50.0.2` installés, depuis le dossier où tu as enregistré ce script :

```powershell
python -m pip install --user cryptography==50.0.2
python .\provision_update_key_windows.py `
  --private-out "D:\CoffreHorsLigne\ovicloud-update-ed25519.pem" `
  --public-out "C:\YELEN-NOTES\config\ovicloud_update_pub.pem"
```

Remplace `C:\YELEN-NOTES` par le dossier réel de l’application (celui qui contient `YelenNotes.exe`) et vérifie que `D:` est un volume NTFS chiffré et déconnectable. L’outil refuse les fichiers déjà présents, chiffre la clé privée, tente de restreindre ses ACL au compte courant, aux Administrateurs et à `SYSTEM`, puis affiche l’identifiant public. Garde la clé privée et la phrase secrète sous ta seule maîtrise; transmets-moi uniquement le fichier public ou son empreinte si tu veux que je vérifie la correspondance. La v1.5.0 ne peut toujours pas appliquer les mises à jour en ligne : cette clé prépare la confiance pour le build suivant, elle n’active pas la fonction dans l’ancienne version.

Pour une installation déjà en service, copiez la clé publique authentifiée dans son dossier `config` avant d’utiliser l’interface. N’écrasez jamais une clé publique différente sans procédure de rotation validée. Les permissions Windows du fichier et du dossier doivent empêcher les comptes non administrateurs de le remplacer.

## 2. Créer et diffuser l'asset commun

Utilisez le script de publication, qui compile le build Windows ONEDIR, passe les tests, exclut `config/`, vérifie la structure, puis signe le payload. Il produit un seul asset signé destiné aux deux canaux. La procédure détaillée est dans [Publication et déploiement des mises à jour](PROCEDURE_PUBLICATION_MISES_A_JOUR_FR.md).

```powershell
.\tools\publish_update_windows.ps1 `
  -Tag "v<VERSION>" `
  -PrivateKey "D:\CoffreHorsLigne\ovicloud-update-ed25519.pem" `
  -ReleaseNotesFile "D:\OviCloudNotes-Releases\notes.txt"
```

Ajoutez `-PublishOnline` seulement après la recette de prépublication. Sans ce paramètre, le fichier signé est produit pour remise manuelle hors ligne. Avec ce paramètre, GitHub Release reçoit le même asset `ovicloud-update-v<VERSION>.zip`, qui peut aussi être copié sur USB et importé dans une version compilée récente. La taille maximale de l'enveloppe en ligne et hors ligne est 257 Mio. Le système refuse une archive source non signée, une clé inconnue, un paquet altéré ou une version incohérente.

## 3. Contrôles avant publication

- Vérifiez l'identifiant Ed25519 affiché et sa correspondance avec la clé publique déjà provisionnée chez les clients.
- Sur copie Windows avec données et licence de test, vérifiez import manuel et canal en ligne, sauvegarde `PRE_UPDATE`, démarrage, conservation de licence/configuration et retour arrière après échec provoqué.
- Confirmez qu'aucune clé privée ou configuration machine n'est incluse dans le ZIP; gardez les journaux de validation.
- Ne diffusez pas largement tant que la recette réelle Windows n'est pas réussie.

La rotation ou révocation de la clé de publication exige une mise à jour de confiance préalable. Ne retirez pas la clé de vérification de licence et ne réémettez pas les licences dans le cadre d'une mise à jour logicielle normale.
