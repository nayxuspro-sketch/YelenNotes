# Bulletins vérifiables hors ligne — OviCloud Notes

<table>
  <tr>
    <td width="62" valign="middle"><img src="../resources/static/images/ovicloud-mark.png" alt="" width="48"></td>
    <td valign="middle"><strong>OVICLOUD NOTES</strong><br><sub>GUIDE FONCTIONNEL · FRANÇAIS</sub></td>
    <td align="right" valign="middle"><a href="GUIDES_OVICLOUD_FR.md">Tous les guides</a></td>
  </tr>
</table>

---

## Sommaire

- [Fonctionnement](#fonctionnement)
- [Clé propre à l’établissement](#clé-propre-à-létablissement)
- [Vérifier dans OviCloud Notes](#vérifier-dans-ovicloud-notes)
- [Vérificateur en ligne de commande (toujours hors réseau)](#vérificateur-en-ligne-de-commande-toujours-hors-réseau)
- [Limites et précautions](#limites-et-précautions)

## Fonctionnement

Chaque bulletin périodique ou annuel PDF est produit séparément, puis assemblé au besoin en un PDF de classe. Chaque page reçoit un QR de vérification et un libellé « Vérification hors ligne ». L’enveloppe QR contient un manifeste compact signé Ed25519; elle ne contient ni nom d’élève ni notes en clair. La signature couvre le texte et le rendu de chaque page. Le vérificateur contrôle toutes les pages, leur ordre/complétude, la signature, l’identité de la clé et l’absence de modification du contenu visible. Depuis la v1.8.44, le bloc du responsable de cycle sur les bulletins post-primaires et secondaires réserve un espace manuscrit entre le titre et le nom complet; le bloc du primaire reste inchangé.

Aucun réseau n’est nécessaire à la génération ou à la vérification. Le lecteur QR et le moteur PDF sont embarqués dans le logiciel; ils n’appellent aucun service Web.

## Clé propre à l’établissement

Au premier bulletin signé, OviCloud Notes crée une clé Ed25519 propre à l’installation dans `<DOSSIER_DONNÉES>\keys\`. Sous Windows, la clé privée est protégée par DPAPI pour le compte Windows qui exécute OviCloud Notes, et le dossier reçoit des ACL restrictives lors du provisionnement de la clé. Ces ACL ne sont pas réécrites à chaque bulletin. Sous Linux, le fichier est limité au compte local (mode `0600`). La clé privée n’est jamais incluse dans le PDF, dans un export public, ni dans le dépôt.

Depuis **Bulletins scolaires**, un Super Admin peut télécharger la clé publique avec **Exporter la clé publique pour la CEB**. Le fichier contient un identifiant d’empreinte `OVC-BUL-…`. Remettez la clé publique et son empreinte à la CEB par un canal authentifié distinct du bulletin (remise physique/USB contrôlée). La CEB doit enregistrer cette clé comme clé de confiance pour l’établissement. **Ne faites pas confiance à une clé découverte uniquement dans le QR** : une clé auto-déclarée ne prouve pas l’identité de l’école.

La clé privée est liée au compte Windows et au poste de signature. Conservez une sauvegarde protégée du profil et du dossier de clés. Une réinstallation sous un autre compte Windows, un déplacement du dossier de données vers un autre PC, ou une restauration de clé hors du profil Windows d’origine peut faire échouer le déchiffrement DPAPI. En cas de message « clé locale illisible », ne supprimez ni ne remplacez le fichier : copiez d’abord tout le dossier `<DOSSIER_DONNÉES>\keys\` en sauvegarde, puis relancez OviCloud Notes sous le même compte Windows et sur le PC qui a créé la clé. Si le déchiffrement échoue encore, la clé doit être restaurée depuis une sauvegarde compatible ou faire l’objet d’une rotation approuvée par la CEB; ne générez pas une nouvelle identité sans cet accord. Les signatures déjà émises restent vérifiables avec l’ancienne clé publique.

## Vérifier dans OviCloud Notes

Un Super Admin ouvre **Bulletins scolaires → Vérifier un bulletin hors ligne**, sélectionne le PDF et la clé publique préalablement approuvée. Le verdict indique le nombre de bulletins/pages vérifiés et l’empreinte de la clé. Toute page absente, tout QR absent/dupliqué, mauvaise clé ou modification du rendu/texte entraîne un refus explicite.

## Vérificateur en ligne de commande (toujours hors réseau)

Avec Python et les dépendances du projet installées sur le poste de vérification, utilisez :

```powershell
python tools\verify_bulletin_pdf.py "D:\Bulletins\bulletins_cm2.pdf" `
  --trusted-key "D:\ClesCEB\ovicloud-bulletin-OVC-BUL-....pem"
```

Le programme ne contacte aucun serveur. Code retour `0` : signatures valides, pages présentes et contenu intact. Code retour `2` : vérification refusée. Une copie de la clé publique doit être conservée dans le registre local des clés de confiance de la CEB.

## Limites et précautions

- Un QR valide avec une clé publique non approuvée prouve seulement que le document correspond à cette clé; il ne prouve pas à lui seul quelle école possède la clé.
- Le contrôle vise le rendu et le texte des pages; les métadonnées PDF non visibles ne constituent pas une preuve scolaire et ne sont pas le contenu signé.
- Le pilote doit vérifier la lisibilité du QR sur les imprimantes et scanners courants, les copies photocopiées, les lots multi-pages et le fonctionnement du build Windows compilé.
- Les tests automatisés couvrent signature valide, mauvaise clé, altération visible et pages manquantes. Ils ne remplacent pas la recette Windows/CEB avec clés de test.
