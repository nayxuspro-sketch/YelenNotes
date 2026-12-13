# Publication et déploiement des mises à jour OviCloud Notes

<table>
  <tr>
    <td width="62" valign="middle"><img src="../resources/static/images/ovicloud-mark.png" alt="" width="48"></td>
    <td valign="middle"><strong>OVICLOUD NOTES</strong><br><sub>GUIDE ADMINISTRATION · FRANÇAIS</sub></td>
    <td align="right" valign="middle"><a href="GUIDES_OVICLOUD_FR.md">Tous les guides</a></td>
  </tr>
</table>

---

## Sommaire

- [Principe : un seul paquet signé, deux canaux](#principe-un-seul-paquet-signé-deux-canaux)
- [Effet sur les licences et les données](#effet-sur-les-licences-et-les-données)
- [Compatibilité des versions historiques](#compatibilité-des-versions-historiques)
- [Publication d'une version (poste Windows du responsable)](#publication-dune-version-poste-windows-du-responsable)
- [Contrôles de recette à chaque version](#contrôles-de-recette-à-chaque-version)

## Principe : un seul paquet signé, deux canaux

La mise à jour **en ligne** et la mise à jour **manuelle hors ligne** utilisent exactement le même fichier :

```text
ovicloud-update-v<version>.zip
```

C'est une enveloppe Ed25519 signée qui contient le build Windows ONEDIR complet, et non un ZIP de sources. Le fichier est publié comme asset d'une GitHub Release; pour les sites sans Internet, ce même fichier est copié sur une clé USB puis importé dans **Administration → Mises à jour → Installer un paquet hors ligne**. Il est interdit de fabriquer un second paquet non signé destiné aux clients.

## Effet sur les licences et les données

Une mise à jour de programme **ne renouvelle, ne réémet et ne réactive aucune licence**. Le client garde son identité de poste. Avant la bascule, le programme :

- authentifie la signature et valide le build avant de créer une sauvegarde ou d'écrire;
- crée une sauvegarde vérifiée de la base;
- exclut les fichiers de configuration locale du paquet distribué;
- recopie la configuration locale de l'installation dans le nouveau dossier, notamment `config/yelen_license.ylic`, `config/yelen_publisher_pub.json` et `config/yelen_notes.ini` lorsqu'ils existent;
- laisse le dossier de données séparé (`C:\ProgramData\YelenNotes\`, ou le chemin configuré) en place;
- garde l'ancienne installation pour le retour arrière.

La licence est liée à l'empreinte de la machine et n'est pas à renouveler pour une mise à jour logicielle normale. **Ne supprimez pas le dossier `config`, ne déplacez pas l'installation sur un autre PC et ne remplacez pas les clés publiques de vérification des licences.** La clé privée de licence Super Admin et la clé privée de publication Ed25519 sont distinctes; aucune clé privée n'est incluse dans un paquet client.

## Compatibilité des versions historiques

La v1.5.0 et les builds antérieurs qui n'intègrent pas l'assistant de remplacement ne peuvent pas s'auto-mettre à jour. Leur **transition initiale** vers un build qui contient l'assistant est un remplacement manuel du dossier programme, une seule fois. Il faut conserver et remettre le dossier `config` historique, puis conserver le dossier de données. Cela ne doit pas demander une nouvelle licence si les fichiers ci-dessus et le même PC sont conservés. Après cette transition, les versions compilées récentes peuvent utiliser les deux voies de mise à jour intégrées.

Si le système demande une réactivation après une mise à jour sur le même PC, arrêtez-vous : ne générez pas une nouvelle licence. Vérifiez d'abord que le dossier `config` et le fichier licence d'origine ont bien été conservés et que l'installation n'a pas été déplacée. Conservez l'ancien dossier et la sauvegarde, puis demandez un diagnostic avant toute réémission.

## Publication d'une version (poste Windows du responsable)

Prérequis : Windows 10/11 x64, checkout complet du dépôt sur `main`, checkout propre, Python/outils de build disponibles, clé publique `config/ovicloud_update_pub.pem` déjà provisionnée et vérifiée, clé privée de mise à jour chiffrée conservée hors du dépôt, ainsi que GitHub CLI authentifié si publication en ligne. Fermez toutes les fenêtres et tous les processus `YelenNotes.exe` lancés depuis le dossier `dist\YELEN-NOTES` avant la compilation : PyInstaller doit remplacer ce dossier et Windows verrouille les bibliothèques chargées par une application ouverte. Ne fournissez jamais la clé privée dans le dépôt ou le chat.

1. Faites relire les changements, mettez `VERSION.txt` à la version finale, validez la suite de tests et fusionnez les changements sur `main`. Avant publication, vérifiez et mettez à jour la documentation livrée : `README.md`, `README.txt`, `docs/GUIDE_UTILISATEUR_FR.md`, `docs/GUIDE_INSTALLATION_DEPLOIEMENT_FR.md`, ainsi que les guides fonctionnels et procédures concernés par les changements. Vérifiez que les menus, fonctions, licences requises, étapes d'installation, versions et liens sont exacts; ne présentez pas une candidate comme un paquet déjà publié.
2. Préparez des notes de version en texte dans un fichier local. Gardez ce fichier et les livrables hors du dépôt.
3. Depuis PowerShell, exécutez la procédure automatisée qui compile ONEDIR, lance la suite complète, construit un ZIP propre sans `config/`, valide sa structure, demande la phrase secrète localement, puis signe une seule fois :

   ```powershell
   .\tools\publish_update_windows.ps1 `
     -Tag "v<VERSION>" `
     -PrivateKey "D:\CoffreHorsLigne\ovicloud-update-ed25519.pem" `
     -ReleaseNotesFile "D:\OviCloudNotes-Releases\notes-v<VERSION>.txt"
   ```

   Remplacez `<VERSION>` par la version finalisée, sans préfixe `v`, dans le chemin du fichier de notes; utilisez le tag `v<VERSION>` dans la commande. Avant l'exécution, vérifiez que `VERSION.txt` contient exactement la version finale et que son tag n'existe pas déjà. Les notes locales doivent refléter les changements livrés et ne pas présenter une candidate comme publiée. Le script refuse une branche autre que `main`, un checkout sale, une clé dans le dépôt, une différence entre tag et version, ou un livrable déjà existant. Le payload intermédiaire et le paquet signé sont créés dans `%USERPROFILE%\OviCloudNotes-Releases\`, hors du dépôt.

4. Le fichier final destiné aux clients est `ovicloud-update-v<VERSION>.zip`. Vérifiez l'identifiant de clé affiché par le signataire; il doit correspondre à la clé publique déjà provisionnée chez les clients. Conservez l'empreinte et une copie de l'asset de façon contrôlée.
5. Pour publier également en ligne, relancez la commande avec `-PublishOnline`. Le script crée la GitHub Release à partir du commit validé et joint ce même asset signé. Il refuse d'écraser une release existante. La release ne doit pas être annoncée comme prête tant que la recette pilote Windows n'est pas terminée.
6. Pour chaque installation hors ligne, copiez **le même asset signé** sur USB puis importez-le dans l'application. Vérifiez l'état de la mise à jour et la nouvelle version après redémarrage.

La commande de publication intégrée est facultative : sans `-PublishOnline`, le script produit seulement le ZIP signé hors ligne. Dans les deux cas, il n'a signé qu'un seul fichier, utilisé ensuite par les deux canaux.

## Contrôles de recette à chaque version

Avant diffusion générale, utilisez une copie de poste Windows avec base et licence de test :

- test d'import manuel du ZIP signé et test de mise à jour depuis GitHub;
- signature incorrecte et paquet altéré rejetés sans déplacement des fichiers;
- sauvegarde `PRE_UPDATE` valide, démarrage et `/etat-sante` réussis;
- vérification du maintien de la licence, de la configuration et de l'empreinte du poste;
- échec de santé provoqué et restauration de l'ancienne installation;
- validation séparée pour édition Super Admin et Poste Client École;
- pour le pilote vocal, confirmer la présence d'une voix française Windows et générer un WAV.

Les tests automatisés du dépôt ne remplacent pas cette recette Windows. Tant que l'application d'une vraie release, la conservation de licence sur installation historique et le rollback sous échec ne sont pas confirmés sur Windows, ne prétendez pas que la mise à jour en ligne a été publiée ou validée.
