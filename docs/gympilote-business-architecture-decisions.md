# Décisions d’architecture — futur GymPilote Business

Ce document prépare une séparation commerciale future. Il ne décrit pas un
service déjà développé et ne modifie pas GymPilote Client.

## Frontière des produits et des données

- **GymPilote Client** reste une installation indépendante par client, avec sa
  base PostgreSQL locale et ses comptes métier, dont le propriétaire créé par
  la première installation.
- **GymPilote Business** sera un produit séparé, avec son propre déploiement,
  son propre compte administrateur et sa propre base. Aucun compte propriétaire
  local ne devient un compte Business.
- Business ne reçoit ni ne centralise les dossiers des membres, paiements,
  présences ou autres données métier. Les échanges futurs sont limités aux
  informations commerciales et techniques strictement nécessaires.

## Identité d’installation, produit et version

- À l’installation, générer un UUID aléatoire et persistant (`installation_id`)
  dans les paramètres locaux. Il identifie cette installation, pas une personne
  ni une organisation à travers plusieurs installations.
- Fournir un identifiant de produit (`gympilote-client`) et une version
  sémantique de l’application. Les mises à jour conservent l’identifiant
  d’installation et enregistrent leur historique localement.
- Ne transmettre aucune télémétrie par défaut. Tout échange distant doit être
  explicite, documenté et minimal.

## Packs et droits fonctionnels

- Basic, Business, Pro et Enterprise sont des offres d’installation; il n’y a
  pas de vente ni d’activation à l’unité de modules métier.
- Le catalogue Business associera à chaque pack des capacités et limites
  versionnées. GymPilote Client les appliquera via une couche centrale de
  capacités; les contrôles backend restent obligatoires, même si une fonction
  est masquée dans l’interface.
- Une évolution de pack modifie les capacités sans migrer ni déplacer les
  données métier du client. Les changements de limites doivent définir une
  transition sûre pour les données déjà présentes.

## Modèle de licence et vérification

- Business émettra un document de licence signé numériquement contenant au
  minimum l’identifiant d’installation, le produit, le pack, les capacités,
  les dates d’effet et une version de format.
- Client embarque uniquement la clé publique de vérification. La clé privée
  de signature reste protégée dans l’environnement Business et n’est jamais
  distribuée avec l’application.
- La vérification de signature et l’application des capacités se font
  localement. Une vérification en ligne pourra actualiser la licence, sans
  être requise pour les opérations locales quotidiennes.
- En absence d’Internet, conserver la dernière licence signée valide et
  appliquer une période de tolérance définie par contrat. Une coupure réseau ne
  doit pas bloquer l’accès aux données ni créer une dépendance opérationnelle
  permanente à Business. Le comportement après échéance doit être défini avant
  la commercialisation et préserver l’accès aux données et aux fonctions
  essentielles d’administration/export.
- Aucun ping de licence ne contiendra de données membres ou financières.

## Distribution sécurisée des mises à jour

- Publier des manifestes signés décrivant produit, version, plateformes,
  empreintes cryptographiques, prérequis et notes de migration.
- Vérifier signature et empreintes avant installation; rejeter les paquets
  altérés, non signés ou destinés à un autre produit.
- Prévoir une sauvegarde vérifiée, une migration compatible et une procédure
  de retour arrière documentée. Ne jamais supprimer ou recréer la base pour
  effectuer une mise à jour.
- Autoriser un téléchargement ponctuel via Internet ou un support local. Le
  fonctionnement installé n’exige pas une connexion permanente.

## Décisions à confirmer avant de construire Business

Choisir le format de licence et sa durée hors ligne, la politique d’expiration,
les clés de signature et leur rotation, le canal de distribution des mises à
jour, la prise en charge de plusieurs installations par contrat, et la
procédure de révocation en cas de perte ou de remplacement du serveur. Ces
choix n’ont pas d’effet sur l’authentification actuelle de GymPilote Client.
