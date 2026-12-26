# Bibliothèque pédagogique locale partageable

<table>
  <tr>
    <td width="62" valign="middle"><img src="../resources/static/images/ovicloud-mark.png" alt="" width="48"></td>
    <td valign="middle"><strong>OVICLOUD NOTES</strong><br><sub>GUIDE FONCTIONNEL · FRANÇAIS</sub></td>
    <td align="right" valign="middle"><a href="GUIDES_OVICLOUD_FR.md">Tous les guides</a></td>
  </tr>
</table>

---

## Sommaire

- [Objectif et périmètre](#objectif-et-périmètre)
- [Ajouter et retrouver une ressource](#ajouter-et-retrouver-une-ressource)
- [Échange hors ligne](#échange-hors-ligne)
- [Stockage et sauvegarde](#stockage-et-sauvegarde)
- [Migration et disponibilité](#migration-et-disponibilité)
- [Version](#version)

## Objectif et périmètre

La bibliothèque conserve des fiches, exercices, images et audios liés à une notion, avec un classement libre par niveau et matière. Les fichiers sont stockés dans le répertoire de données de YelenNotes, séparé du programme et de la base SQLite : ils restent consultables hors Internet sur le poste ou le serveur qui héberge les données.

Chaque établissement dispose de son propre espace. Les enseignants et les personnes autorisées voient les ressources de l'établissement actif; un enseignant peut retirer ses propres ajouts, tandis que la permission de gestion autorise la suppression de toutes les ressources de l'établissement. Les actions d'ajout, d'import et de suppression sont journalisées. L'accès est contrôlé par les permissions `library.view`, `library.create`, `library.manage` et `library.export`.

## Ajouter et retrouver une ressource

Dans **Bibliothèque pédagogique**, filtrez par niveau ou matière et recherchez un mot du titre, de la description ou de la notion. Les formats admis sont PDF, PNG, JPEG, MP3, WAV et OGG; chaque fichier est limité à 25 Mio. Le contenu est contrôlé par rapport à son extension, stocké sous un nom aléatoire et servi en téléchargement avec l'en-tête `nosniff`. Les fichiers ne sont pas interprétés ni exécutés par l'application.

**Droits de partage :** l'établissement et la personne qui ajoute un document doivent s'assurer qu'ils ont le droit de le conserver et de le partager. La bibliothèque ne vérifie ni la licence des contenus, ni les droits d'auteur, ni l'identité de leur auteur. N'importez que des paquets et ressources provenant d'une source de confiance.

## Échange hors ligne

1. Dans le poste source, filtrez la liste si nécessaire puis choisissez **Exporter**. Le paquet ZIP contient les fichiers et les métadonnées de la sélection, mais aucun nom d'utilisateur ni identifiant de base de données.
2. Transférez ce ZIP par clé USB ou par un partage de fichiers sur le réseau local.
3. Dans le poste destinataire, choisissez **Importer**, puis le ZIP. Le programme vérifie le format, le manifeste, les chemins, les tailles et les empreintes SHA-256 avant d'enregistrer les fichiers. Un paquet invalide est rejeté sans import partiel. Les ressources déjà présentes avec le même titre et la même empreinte sont ignorées.

Un paquet peut contenir jusqu'à 200 ressources et peser au plus 64 Mio; chaque fichier extrait reste limité à 25 Mio et le contenu total décompressé à 256 Mio. Les empreintes protègent contre une corruption accidentelle; le paquet n'est **pas signé** et elles ne prouvent ni l'origine, ni l'authenticité, ni la licence du contenu. Vérifiez la source avant import.

## Stockage et sauvegarde

Les fichiers résident sous `documents/bibliotheque_pedagogique/<identifiant-etablissement>/` dans le répertoire de données runtime. Ils ne sont pas enregistrés dans Git ni dans le dossier du programme. Les nouvelles sauvegardes natives incluent ces fichiers avec la base et les restaurent ensemble; les anciennes archives, antérieures à la bibliothèque, n'en contiennent pas. Pour une sauvegarde externe, copiez également le sous-répertoire de la bibliothèque en plus de SQLite. Lors d'une restauration, restaurez les fichiers et la base du même instant.

## Migration et disponibilité

La migration Alembic `u1d2e3f4a5b6` crée la table et ses index. La fonctionnalité est déclarée disponible pour les licences Monoposte et Multiposte; l'accès effectif dépend des permissions du compte et de la disponibilité générale de la licence active. Aucun protocole de synchronisation automatique ni accès direct réseau entre établissements n'est introduit : l'échange MVP se fait par fichier ZIP via USB ou partage local.

## Version

La bibliothèque est incluse dans la version v1.8.43. Son accès effectif dépend des permissions du compte et de la licence active; l’import/export des ressources reste un échange local par ZIP et ne certifie pas les droits d’auteur ni l’origine des fichiers. La disponibilité de l’asset Windows et les consignes de mise à jour figurent dans [la release officielle](https://github.com/nayxuspro-sketch/YelenNotes/releases/tag/v1.8.43).
