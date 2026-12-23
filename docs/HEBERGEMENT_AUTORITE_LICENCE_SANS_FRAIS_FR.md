# Héberger l’autorité de licences sans abonnement

**But :** proposer une synchronisation en ligne occasionnelle, sans hébergeur ni nom de domaine payant, tout en gardant l’échange de fichiers pour les postes isolés. Ce guide décrit une architecture cible; il ne signifie pas que l’autorité est déjà déployée ou prête à recevoir des licences réelles.

> **Alerte de sécurité — rotation des clés :** une ancienne clé privée de déploiement est présente dans l’historique public du dépôt et doit être considérée comme compromise. Ne l’utilisez jamais pour signer de nouvelles licences ou des baux, en ligne ou hors ligne. La mise à jour Windows officielle et signée **v1.8.39** fournit la nouvelle clé publique et la prise en charge de la transition des licences historiques; elle n’installe pas la clé privée du Super Admin et ne migre pas automatiquement tous les postes clients. Suivez la [procédure de rotation compatible](PROCEDURE_ROTATION_CLE_LICENCE_FR.md). Préservez les licences, les sauvegardes et les données scolaires existantes.

## Rotation progressive sans perte des licences existantes

La version officielle v1.8.39 publiée contient le mécanisme d’import de transition et la nouvelle clé publique de confiance (`YELEN-PUB-20261222-215539-596A`). L’outil `tools/prepare_license_key_rotation.py` prépare des fichiers; il n’active pas la nouvelle clé et ne modifie pas l’installation ni le registre. **N’exécutez que la copie du script dont la provenance et la version ont été vérifiées; n’utilisez pas un script modifié localement ou récupéré d’un dossier de test.** Pour l’ordre des opérations, la vérification de l’installation Super Admin et la migration de chaque client, suivez la [procédure de rotation compatible](PROCEDURE_ROTATION_CLE_LICENCE_FR.md).

Après avoir installé la v1.8.39 officielle, le responsable Super Admin peut préparer la migration sur l’ordinateur de confiance qui possède le registre. Sous Windows, avec Python et les dépendances du dépôt installés, la commande ressemble à :

```powershell
py -3.12 tools\prepare_license_key_rotation.py `
  --data-dir "$env:PROGRAMDATA\YelenNotes" `
  --output-dir "E:\OviCloud-Key-Rotation"
```

Adaptez `--data-dir` au dossier réellement utilisé; le chemin ci-dessus n’est que le défaut Windows. Choisissez un chemin de sortie qui n’existe pas, sur un volume chiffré et **hors du dépôt Git**. Sous Windows, l’outil restreint les ACL du dossier de préparation avant d’y écrire la clé privée; si cette protection échoue, il abandonne et nettoie le dossier temporaire. Il refuse aussi un registre vide, valide les licences existantes avec l’ancienne clé, puis crée une nouvelle paire et un fichier de transition contenant uniquement les séries et empreintes SHA-256 des jetons. Si une licence ne correspond pas à l’ancienne clé attendue, l’outil s’arrête sans publier ni remplacer la configuration : ne contournez pas ce contrôle.

La sortie privée `yelen_deployment_edition.json` reste exclusivement sur l’installation Super Admin et doit être protégée par les ACL Windows et le chiffrement du disque. Pour activer la paire préparée, arrêtez l’application Super Admin, conservez une sauvegarde protégée de sa configuration, puis copiez **les deux** fichiers `yelen_deployment_edition.json` et `yelen_publisher_pub.json` depuis le dossier de sortie vers son dossier `config`. Ne copiez jamais la clé privée vers le dépôt, le build client ou un poste client. Redémarrez et vérifiez que l’édition Super Admin est reconnue, mais **n’émettez aucune nouvelle licence** avant que le paquet et l’allowlist aient été installés sur les postes concernés.

Pour préparer la mise à jour client, placez uniquement `yelen_publisher_pub.json` dans `dist/YELEN-NOTES/config/` **avant** de créer le payload, avec `tools/build_frozen_update_zip.py`. Le paquet Windows remplacera cette clé publique uniquement après vérification de sa signature de mise à jour indépendante. Si la validation du payload échoue, ne distribuez rien et ne retirez pas l’ancienne configuration des sauvegardes. Le fichier `legacy_license_allowlist.json` est ensuite importé sur les postes clients concernés depuis l’écran d’activation. Il n’accorde aucune licence nouvelle : il autorise seulement les jetons historiques exacts déjà répertoriés.

**Ordre obligatoire :** publier et installer le logiciel de migration; préparer et tester les fichiers sur une copie; sauvegarder puis activer les deux clés sur Super Admin; construire et distribuer le paquet Windows officiel signé avec la nouvelle clé publique; importer l’allowlist signée sur les postes clients; vérifier des licences historiques et une nouvelle licence; seulement ensuite reprendre les émissions. Pendant la transition, les postes peuvent avoir besoin d’importer leur fichier de migration avant de retrouver l’accès normal. Aucune étape ne doit supprimer, chiffrer ou déplacer les données scolaires. Gardez les sauvegardes protégées jusqu’à la fin de la vérification.

## Choix recommandé

Pour éviter des frais récurrents, héberger le service sur un ordinateur déjà disponible et maintenu allumé (de préférence dédié à l’administration des licences, pas au travail scolaire quotidien) :

- un sous-domaine dynamique gratuit, par exemple DuckDNS, donne un nom stable sans acheter de domaine;
- Caddy peut terminer HTTPS avec un certificat Let’s Encrypt gratuit;
- le serveur applicatif reste sur `127.0.0.1:5000`; un proxy public ne transmet que `POST /licence/api/lease`;
- le client utilise `authority_url = https://<sous-domaine>` et vérifie cryptographiquement chaque réponse;
- les postes clients ne contactent le serveur que lors d’une vérification/renouvellement, pas en permanence. Le bail signé reste utilisable hors ligne jusqu’à son échéance (30 jours au maximum, selon la configuration).

Exemple de règle Caddy, à adapter au nom choisi :

```caddyfile
licences-exemple.duckdns.org {
    @lease_api {
        path /licence/api/lease
        method POST
    }
    handle @lease_api {
        reverse_proxy 127.0.0.1:5000
    }
    handle {
        respond "Not found" 404
    }
}
```

Caddy doit pouvoir obtenir et renouveler le certificat. Cela nécessite généralement que les ports entrants 80 et 443 du routeur aboutissent au serveur. Dans `config/yelen_notes.ini`, côté serveur, activer `authority_enabled = true`; côté client connecté, mettre l’URL HTTPS dans `authority_url`. Garder `lease_enabled = false` sur les clients connectés sauf si le mode fichier doit aussi être utilisé.

Dans la section `[security]`, `trusted_proxy_hops = 1` ne convient que si Waitress n’est joignable que par ce proxy local. Ne jamais écouter Waitress sur toutes les interfaces dans cette configuration. Le proxy ci-dessus ne publie pas l’interface d’administration; celle-ci reste accessible localement par l’administrateur.

## Conditions indispensables avant une exposition publique

L’installation actuelle **n’est pas encore prête pour la production publique**. Le endpoint Flask et la vérification des baux existent, mais il faut d’abord :

1. **Isoler l’autorité** : générer une clé de signature des baux dédiée, distincte des clés de licences et de mises à jour; distribuer uniquement sa clé publique aux clients; protéger la clé privée hors du dépôt.
2. **Séparer les données** : ne pas exposer la base scolaire d’une école. L’autorité ne devrait garder que le registre minimal des licences et révocations, sans élèves, notes, finances ni comptes scolaires.
3. **Durcir l’anti-rejeu et l’anti-restauration** : remplacer l’horodatage actuel par un compteur monotone conservé côté autorité, par licence/poste. Le client compare déjà les réponses signées au dernier numéro de séquence enregistré et refuse un retour en arrière détectable; son stockage reste best-effort si un administrateur restaure les fichiers locaux.
4. **Limiter le débit et surveiller** : un limiteur local par IP est maintenant présent (20 requêtes par 15 minutes par défaut). Il est borné en mémoire et convient uniquement à un seul processus; ce n’est ni un WAF ni une protection DDoS. Le proxy doit filtrer les autres routes et les journaux ne doivent jamais contenir le jeton complet.
5. **Tester la restauration et la récupération** : sauvegarder le registre et les clés séparément, tester leur restauration, les révocations, les baux expirés, le mode hors ligne et l’export des données.

Ne pas activer des baux réels tant que ces points ne sont pas satisfaits. L’API ne doit recevoir que les identifiants techniques nécessaires; aucune donnée scolaire n’est requise.

## Vérifier si l’hébergement maison est possible

Avant d’installer quoi que ce soit, vérifier que le fournisseur Internet permet les connexions entrantes (pas de CGNAT bloquant), que le routeur permet de transmettre les ports 80/443 et qu’un ordinateur peut rester allumé. Si ces conditions échouent, **ne pas payer ni contourner la sécurité** : utiliser l’échange de fichiers JSON signé déjà disponible. Un ordinateur connecté de confiance exporte la réponse; elle est transférée au poste isolé par clé USB. Cela n’offre pas une révocation immédiate, mais n’exige aucun serveur public et le poste n’a pas besoin d’Internet.

## Coût et disponibilité

Le DNS dynamique et les certificats TLS peuvent être gratuits; l’ordinateur, l’électricité et l’accès Internet ne le sont pas nécessairement. Une connexion résidentielle peut changer d’adresse, être coupée ou être derrière du CGNAT. Cette solution évite un abonnement d’hébergement, mais n’offre ni disponibilité garantie ni secours automatique. Si le serveur est indisponible, un client doté d’un bail valide continue hors ligne jusqu’à l’échéance; un client sans bail frais devra attendre le rétablissement ou utiliser le processus manuel.
