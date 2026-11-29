# Procédure de signature des mises à jour — OviCloud Notes

Cette procédure est destinée au **Super Admin**, responsable de la publication et de la garde hors ligne de la clé. La signature de mise à jour est indépendante des clés de licence et d’édition Super Admin. **Ne réutilisez jamais `yelen_deployment_edition.json` ni `yelen_publisher_pub.json`.**

## État de compatibilité

Dans une installation Python source, les routes **Mises à jour en ligne** et **Importer une mise à jour** n’acceptent que l’enveloppe Ed25519 signée; un ZIP historique sans signature est refusé. Dans le code courant, l’édition Windows compilée peut préparer une distribution ONEDIR signée puis lancer un helper PowerShell externe pour la bascule, le redémarrage, le contrôle de santé et le rollback. **Recette Windows partielle :** une bascule simulée sur une copie ONEDIR a réussi, avec redémarrage et réponse de santé 200; le dossier précédent a été conservé. Une première tentative avait été refusée lorsqu’une autre instance utilisait l’exécutable. Le rollback après échec contrôlé et l’application d’un véritable paquet signé via la route en ligne restent à tester; ne publiez pas de release pilote avant ces contrôles. L’installation v1.5.0 ne contient pas ce helper : son passage à une build ultérieure doit se faire par la procédure manuelle. Tant que chaque installation n’a pas reçu, par un canal de confiance, `config/ovicloud_update_pub.pem`, les mises à jour signées par l’interface restent refusées. Le démarrage, les données scolaires et les licences ne sont pas modifiés par cette exigence. Pour une installation Python source, `cryptography` doit être installé dans le même environnement Python que l’application (par exemple `python -m pip install cryptography==50.0.2`); une édition compilée doit inclure cette dépendance dans son build Windows.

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

## 2. Signer un paquet de release

Préparez le ZIP officiel complet, contrôlez son contenu et sa version `VERSION.txt`, puis exécutez :

```powershell
python tools/sign_update_bundle.py `
  "D:\Builds\ovicloud-notes-source.zip" `
  "D:\Builds\ovicloud-update-v1.5.1.zip" `
  --private-key "D:\CoffreHorsLigne\ovicloud-update-ed25519.pem"
```

Saisissez la phrase secrète quand elle est demandée. L’outil valide d’abord la structure du ZIP et lie sa version, sa taille et son empreinte SHA-256 dans un manifeste canonique signé Ed25519. La charge signée est plafonnée à 256 Mio (enveloppe téléchargée : 257 Mio); l’import de ZIP hors ligne depuis l’interface Web reste plafonné à 65 Mio. La taille réelle de la distribution ONEDIR doit être mesurée sur le build Windows pilote avant publication. Il refuse d’écraser un paquet signé déjà présent; choisissez un nouveau chemin pour chaque tentative ou passez `--force` uniquement après vérification et sauvegarde du livrable existant (remplacement atomique). Joignez à la release GitHub l’asset signé dont le nom correspond exactement au tag, par exemple `ovicloud-update-v1.5.1.zip` pour le tag `v1.5.1`. **Ne publiez pas encore une distribution ONEDIR signée en la présentant comme installable par mise à jour en ligne : le code de bascule n’a pas été validé sur Windows.** La v1.5.0 installée ne contient pas l’assistant et ne peut pas bénéficier de cette fonction. Ne remplacez pas l’archive source historique par l’enveloppe; ne joignez jamais de clé privée.

## 3. Contrôles avant publication

- Vérifiez que la version de `VERSION.txt` correspond au tag et à celle affichée par l’outil.
- Vérifiez l’identifiant de clé affiché et que la clé publique correspond à celle déjà provisionnée chez les clients.
- Essayez l’installation en ligne et l’import hors ligne sur une copie de test, avec une copie de base et de licence fictives; contrôlez la sauvegarde `PRE_UPDATE`, le redémarrage et la conservation des données.
- Confirmez le rejet d’un ZIP source non signé et d’un asset altéré; conservez le journal de validation.
- Faites la recette sur Windows (installations Super Admin et Kit Client École séparément) avant d’annoncer la release.

La rotation ou révocation de clé exige une mise à jour de confiance préalable et une procédure pilote. Ne retirez pas l’ancienne clé ni ne modifiez les clés historiques de licence dans le cadre d’une simple publication.
