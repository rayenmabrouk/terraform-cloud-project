# Projet Terraform et CI/CD — Compte rendu

**Conception et déploiement automatisé d'une plateforme Cloud complète sur AWS**

| | |
|---|---|
| **Étudiant** | Rayene Mabrouk |
| **Établissement** | EPI Digital School — Sousse |
| **Parcours** | Cloud Computing et Réseaux |
| **Mode de travail** | Individuel |
| **Cloud** | AWS (AWS Academy Learner Lab, région `us-east-1`) |
| **Date** | Novembre 2026 |

## Sommaire

1. Introduction et objectifs
2. Contexte et contraintes de l'environnement
3. Démarche et déroulement du travail
4. Architecture
5. Organisation du dépôt et conventions
6. Backend distant et gestion de l'état
7. Modules Terraform
8. Environnements
9. Choix de sécurité
10. Pipeline CI/CD
11. Application, déploiement blue/green et supervision
12. Tests et résultats
13. Estimation des coûts
14. Difficultés rencontrées et solutions
15. Améliorations possibles
16. Conclusion

---

## 1. Introduction et objectifs

Une organisation souhaite héberger une application Web dans le Cloud. L'infrastructure doit être hautement disponible, protéger les instances et la base de données dans des sous-réseaux privés, résister à la panne d'une instance et répartir les requêtes entre plusieurs serveurs.

L'objectif du projet est de décrire toute cette infrastructure en code avec Terraform, de façon **modulaire, sécurisée et reproductible**, puis de la déployer, la tester et la détruire de manière contrôlée.

Objectifs pédagogiques traités :

- concevoir une architecture Cloud fiable et sécurisée ;
- développer des modules Terraform réutilisables ;
- gérer plusieurs environnements (dev, test, prod) avec des états séparés ;
- mettre en place un backend distant pour l'état Terraform ;
- gérer les secrets sans les enregistrer dans le dépôt Git ;
- tester, documenter et présenter l'infrastructure.

### 1.1 Le projet en chiffres

<div class="kpis">
<div><b>7</b><span>modules Terraform</span></div>
<div><b>3</b><span>environnements</span></div>
<div><b>46</b><span>ressources en dev</span></div>
<div><b>0 s</b><span>d'interruption pendant un changement de version</span></div>
<div><b>96 %</b><span>requêtes servies pendant la panne</span></div>
<div><b>0</b><span>secret dans Git</span></div>
</div>

## 2. Contexte et contraintes de l'environnement

Le projet a été réalisé sur un compte **AWS Academy Learner Lab**. Cet environnement impose des contraintes qui ont orienté plusieurs choix techniques :

| Contrainte du Learner Lab | Conséquence | Solution retenue |
|---|---|---|
| Régions limitées | `eu-west-3` (exemple de l'énoncé) indisponible | Déploiement en `us-east-1` |
| Création de rôles IAM interdite | Pas de rôle dédié aux instances ni de fournisseur OIDC | Profil existant `LabInstanceProfile` |
| SCP bloquant `s3:GetBucketObjectLockConfiguration` | La ressource `aws_s3_bucket` échoue à la lecture | Contournement décrit en sections 6.3 et 7.3 |
| Identifiants temporaires (session de 4 h) | Les clés changent à chaque session | Aucun identifiant dans le code ; AWS CLI configurée localement ; GitHub Secrets chiffrés pour le pipeline, mis à jour par script |
| Budget de 50 USD | Les ressources payantes consomment le budget | Environnement détruit après chaque démonstration |

Outils utilisés : Terraform 1.16.2, fournisseur `hashicorp/aws` 5.100.0, AWS CLI 2.37, Git, GitHub CLI, GitHub Actions et PowerShell sous Windows 11.

## 3. Démarche et déroulement du travail

Le travail a suivi une progression en huit étapes : chaque étape n'a commencé qu'une fois la précédente vérifiée (`fmt`, `validate`, `plan`, puis contrôle du résultat dans AWS).

<div class="fig"><img src="figures/fig-demarche.png" alt=""><p><b>Figure 1</b> — Les huit étapes du projet</p></div>

| Étape | Objectif | Actions principales | Résultat |
|---|---|---|---|
| 1. Préparation | Disposer d'un poste et d'un compte opérationnels | Démarrage du Learner Lab, configuration de l'AWS CLI, vérification de l'identité (`aws sts get-caller-identity`), création du dépôt Git | Accès AWS validé, dépôt initialisé |
| 2. Bootstrap | Créer le stockage de l'état Terraform | Configuration `bootstrap/`, `apply`, puis `init -migrate-state` | Bucket d'état durci, état migré dans S3 |
| 3. Modules | Écrire un code réutilisable | `network`, `security`, `storage`, `load-balancer`, `compute`, `database` ; `fmt` + `validate` sur chaque module ; un commit par module | 6 modules validés et documentés |
| 4. Environnement dev | Assembler et déployer | `init`, `plan -out=tfplan`, revue du plan, `apply tfplan` | 40 ressources créées en ≈ 12 min |
| 5. Tests | Prouver le bon fonctionnement | Page Web, répartition, panne, Auto Scaling, sécurité de la base | 9 tests sur 9 validés |
| 6. test / prod | Décliner sans dupliquer | Mêmes modules, variables différentes, clé d'état propre | 3 environnements isolés |
| 7. Pipeline | Automatiser et contrôler | Workflow GitHub Actions, secrets chiffrés, GitHub Environments avec approbation | Prod déployée par le pipeline après approbation |
| 8. Clôture | Ne rien laisser tourner, documenter | `terraform destroy` (dev puis prod), rédaction du compte rendu, captures | Coût nul hors bucket d'état |

## 4. Architecture

### 4.1 Schéma

<div class="fig big"><img src="architecture.png" alt=""><p><b>Figure 2</b> — Architecture cible de l'environnement dev</p></div>

Une fois déployée, la carte des ressources du VPC générée par AWS confirme la structure : six sous-réseaux répartis sur deux zones, chacun associé à sa table de routage.

<div class="fig"><img src="captures/34-vpc-resource-map.png" alt=""><p><b>Figure 3</b> — Carte des ressources du VPC <code>cloud5-dev-vpc</code> générée par AWS</p></div>

### 4.2 Plan d'adressage

Les sous-réseaux sont calculés automatiquement à partir du CIDR du VPC avec la fonction `cidrsubnet()`. Avec `10.20.0.0/16`, on obtient exactement le plan demandé par l'énoncé :

| Sous-réseau | CIDR | Zone |
|---|---|---|
| Public A | 10.20.1.0/24 | us-east-1a |
| Public B | 10.20.2.0/24 | us-east-1b |
| Privé App A | 10.20.11.0/24 | us-east-1a |
| Privé App B | 10.20.12.0/24 | us-east-1b |
| Privé DB A | 10.20.21.0/24 | us-east-1a |
| Privé DB B | 10.20.22.0/24 | us-east-1b |

### 4.3 Flux

`Utilisateur → Internet Gateway → ALB (public) → instance Web (app) → RDS (db)`

Chaque niveau n'accepte que le trafic du niveau précédent :

<div class="fig"><img src="figures/fig-sg.png" alt=""><p><b>Figure 4</b> — Chaîne des Security Groups : seul le flux vert est autorisé</p></div>

## 5. Organisation du dépôt et conventions

```
terraform-cloud-project/
├── .github/workflows/
│   └── terraform.yml       # pipeline CI/CD (GitHub Actions)
├── bootstrap/              # création du bucket d'état (état local puis migré)
├── modules/
│   ├── network/            # VPC, sous-réseaux, IGW, NAT, routage, endpoint S3
│   ├── security/           # Security Groups chaînés
│   ├── load-balancer/      # ALB, Target Group, listeners
│   ├── compute/            # Launch Template, ASG, scaling, application Live Ops
│   ├── database/           # RDS, subnet group, parameter group
│   ├── storage/            # bucket S3 projet
│   └── monitoring/         # tableau de bord CloudWatch, alarmes, SNS
├── environments/
│   ├── dev/                # environnement déployé et testé
│   ├── test/
│   └── prod/
├── scripts/
│   └── set-github-secrets.ps1   # copie les identifiants du lab dans GitHub Secrets
├── docs/                   # rapport, schéma, captures
├── .gitignore
└── .gitattributes
```

Chaque module contient `main.tf`, `variables.tf`, `outputs.tf`, `versions.tf` et un `README.md` (usage, entrées, sorties, exemple).

**Conventions appliquées :**

- **Nommage** : `<projet>-<environnement>-<ressource>`, par exemple `cloud5-dev-alb` ou `cloud5-dev-sg-app`.
- **Tags obligatoires** : `Project`, `Environment`, `Owner` et `ManagedBy`, appliqués automatiquement à toutes les ressources par le bloc `default_tags` du fournisseur.
- **Variables** : en `snake_case`, typées, décrites, et validées sur les valeurs critiques (CIDR, environnement, nombre d'AZ, `min_size >= 2`, classe RDS…).
- **`locals`** pour les noms et tags communs, **`for_each`** pour créer une ressource par zone sans duplication.
- **Aucune dépendance implicite cachée** : l'ordre de création est déduit des références entre modules (`module.network.vpc_id`, etc.), sans `depends_on` artificiel.
- **Git** : un commit par modification cohérente, au format *Conventional Commits* (`feat(network): …`, `chore: …`). Fin de lignes LF imposée par `.gitattributes`.
- **Fichiers exclus** (`.gitignore`) : `.terraform/`, `*.tfstate*`, `tfplan`, `plan.txt`, `backend.hcl`, `bootstrap/terraform.tfvars`, les fichiers `*.secret.tfvars`, et les fichiers de verrou des modules.

## 6. Backend distant et gestion de l'état

### 6.1 Exigences et réalisation

| Exigence (§16.1) | Réalisation |
|---|---|
| Stockage distant | Bucket S3 `cloud5-tfstate-530008597446` |
| Chiffrement | SSE-S3 (AES256) et paramètre `encrypt = true` du backend |
| Versioning | Activé ; versions anciennes expirées après 90 jours |
| Verrouillage | `use_lockfile = true` : verrou natif S3, sans DynamoDB |
| Séparation des états | Une clé par environnement : `dev/`, `test/`, `prod/`, `bootstrap/` |
| Accès limité | Blocage complet de l'accès public, ACL désactivées, refus des requêtes non TLS |

Le verrou natif `use_lockfile` nécessite **Terraform ≥ 1.10**. L'énoncé cite `required_version = ">= 1.6.0"` tout en utilisant `use_lockfile` dans son exemple. La contrainte a donc été relevée à `>= 1.10.0`.

### 6.2 Bootstrap

Le bucket d'état ne peut pas être géré par une configuration qui l'utilise déjà comme backend. Une configuration séparée `bootstrap/` le crée d'abord avec un état local. Elle ajoute ensuite le bloc `backend "s3"` et migre son propre état dans le bucket (`terraform init -migrate-state`), sous la clé `bootstrap/terraform.tfstate`. Ainsi, aucun état ne reste uniquement sur le poste de travail.

<div class="fig"><img src="figures/fig-backend.png" alt=""><p><b>Figure 5</b> — Un seul bucket d'état, une clé par configuration</p></div>

<div class="fig"><img src="captures/02-backend.png" alt=""><p><b>Figure 6</b> — <code>terraform init -migrate-state</code> : l'état du bootstrap est copié dans le backend S3</p></div>

<div class="box res">

**Résultat.** L'état est stocké dans S3, chiffré, versionné et protégé par un verrou : deux exécutions simultanées sur le même environnement sont impossibles.

</div>

### 6.3 Contournement de la SCP du Learner Lab

Au premier `apply`, la création du bucket a réussi, mais la lecture qui suit a été refusée :

```
not authorized to perform: s3:GetBucketObjectLockConfiguration ...
with an explicit deny in a service control policy
```

La ressource `aws_s3_bucket` du fournisseur AWS lit systématiquement cette configuration ; elle est donc inutilisable dans ce compte. Solution : le bucket est créé une seule fois, Terraform le référence par une source de données (`data "aws_s3_bucket"`), et Terraform gère toujours tout son durcissement (versioning, chiffrement, blocage public, propriété, cycle de vie, politique TLS). L'entrée orpheline a été retirée de l'état avec `terraform state rm`, sans rien supprimer dans AWS.

## 7. Modules Terraform

### 7.1 `network`

- VPC avec résolution DNS activée (nécessaire aux noms d'hôte RDS).
- 6 sous-réseaux créés avec `for_each` sur les zones de disponibilité.
- Variable `nat_mode` : `none` (aucune NAT), `single` (une NAT partagée, dev/test) ou `per_az` (une NAT par zone, prod). Une table de routage par zone pour le niveau app, afin qu'en `per_az` le trafic reste dans sa zone.
- Table de routage DB sans aucune route par défaut.
- Endpoint S3 de type Gateway, gratuit, associé aux tables de routage app.

### 7.2 `security`

Trois Security Groups chaînés (`sg-alb` → `sg-app` → `sg-db`), chaque règle étant une ressource distincte. Les règles référencent des Security Groups et non des adresses IP : elles restent valides quand l'Auto Scaling Group remplace les instances (détail en section 9).

### 7.3 `storage`

Bucket S3 privé du projet : versioning, chiffrement AES256, blocage public, ACL désactivées, refus du transport non TLS, cycle de vie (journaux `logs/` supprimés après 30 jours, anciennes versions après 30 jours, téléversements incomplets après 7 jours).

À cause de la même SCP que pour le bucket d'état, le bucket est déclaré dans une **pile CloudFormation pilotée par Terraform** (`aws_cloudformation_stack`, modèle généré avec `jsonencode()`). Terraform ne lit que la pile, jamais la configuration du bucket ; l'infrastructure reste entièrement en code, et `terraform destroy` supprime la pile et le bucket.

### 7.4 `load-balancer`

- ALB public dans les deux sous-réseaux publics, `drop_invalid_header_fields = true` (protection contre le *request smuggling*).
- Target Group HTTP avec health check `GET /` attendant un code 200, toutes les 15 s ; 2 échecs consécutifs rendent une cible *unhealthy* (≈ 30 s).
- Listener 80. Si la variable `certificate_arn` est renseignée, un listener 443 (politique TLS 1.2/1.3) est créé et le port 80 redirige en 301 vers HTTPS, sans modification du code.

### 7.5 `compute`

- AMI Amazon Linux 2023 résolue au moment du plan via le paramètre SSM public (aucun identifiant d'AMI codé en dur).
- Launch Template durci : IMDSv2 obligatoire, volume racine gp3 chiffré, aucune clé SSH.
- `user_data` (gabarit `templatefile`) : installe l'application **Cloud5 Live Ops** (Python) comme service systemd ; le code est livré compressé par Terraform (`base64gzip`). Détails en section 11.
- Auto Scaling Group sur les deux sous-réseaux app, `health_check_type = "ELB"` (une instance déclarée défaillante par l'ALB est remplacée), déploiement **blue/green** (section 11.3), politique de suivi de cible sur l'utilisation CPU moyenne (50 %), métriques EC2 à la minute.
- `desired_capacity` est ignoré après création (`ignore_changes`) : la capacité appartient ensuite à la politique de scaling.

### 7.6 `database`

- RDS PostgreSQL 16 (`db.t3.micro` en dev), stockage gp3 chiffré, `publicly_accessible = false`.
- Groupe de sous-réseaux limité aux sous-réseaux DB, groupe de paramètres imposant `rds.force_ssl = 1` et journalisant les connexions.
- **Mot de passe géré par RDS** (`manage_master_user_password = true`) : il est généré et stocké dans Secrets Manager. Il n'apparaît ni dans le code, ni dans les tfvars, ni dans l'état Terraform.
- Protection contre la suppression et snapshot final pilotés par variable : désactivés en dev pour une destruction rapide, prévus en prod.

### 7.7 `monitoring`

- Tableau de bord CloudWatch `<prefix>-overview` : requêtes, cibles saines / en panne, instances en service, codes HTTP, CPU du tier web et de la base.
- Quatre alarmes : cible en panne, erreurs 5xx, CPU élevé du tier web, CPU élevé de la base.
- Topic SNS `<prefix>-alerts` avec souscription e-mail optionnelle (`alert_email`).

## 8. Environnements

Chaque environnement possède son propre dossier, ses variables et son propre état ; les modules restent communs. Les différences de capacité passent uniquement par des variables.

| Paramètre | dev | test | prod |
|---|---|---|---|
| Clé d'état | `dev/terraform.tfstate` | `test/terraform.tfstate` | `prod/terraform.tfstate` |
| CIDR VPC | 10.20.0.0/16 | 10.30.0.0/16 | 10.40.0.0/16 |
| NAT | `single` | `single` | `per_az` |
| Instances | t3.micro, 2 à 4 | t3.micro, 2 à 4 | t3.small, 2 à 6 |
| RDS | db.t3.micro, mono-AZ | db.t3.micro, mono-AZ | db.t3.small, Multi-AZ |
| Protection suppression | non | non | oui |
| Approbation avant apply | non | oui (GitHub Environment) | oui (GitHub Environment) |
| Ressources planifiées | 40 | 40 | 42 (2 NAT + 2 EIP) |

Les trois environnements partagent exactement le même code ; seuls `terraform.tfvars` et la clé d'état diffèrent. **dev** a été déployé et testé manuellement ; **prod** a été déployé de bout en bout par le pipeline CI/CD avec approbation, puis détruit ; **test** est validé et planifié par le pipeline. La différence de 42 ressources en prod (contre 40) illustre bien l'effet des variables : `nat_mode = "per_az"` crée une NAT Gateway et une Elastic IP par zone.

<div class="fig"><img src="captures/03-apply-dev.png" alt=""><p><b>Figure 7</b> — <em>Apply complete! Resources: 40 added</em> — sorties de l'environnement (URL de l'ALB, adresse RDS…)</p></div>

## 9. Choix de sécurité

| Règle de l'énoncé (§8) | Mise en œuvre |
|---|---|
| L'ALB accepte HTTP/HTTPS depuis Internet | `sg-alb` : 80 ouvert ; 443 ouvert uniquement si un certificat est fourni |
| Les instances n'acceptent le Web que depuis l'ALB | `sg-app` : port 80 depuis `sg-alb` uniquement |
| La base n'accepte que le SG applicatif | `sg-db` : 5432 depuis `sg-app` uniquement, aucune sortie |
| Aucun secret dans Git | Mot de passe RDS généré par AWS ; aucune clé d'accès dans le dépôt ; tfvars sans valeur sensible |
| Accès administratif limité et justifié | Aucune clé SSH, port 22 fermé partout ; administration prévue via SSM Session Manager |
| Buckets S3 non publics | Blocage public complet sur les deux buckets, ACL désactivées |
| Chiffrement des données sensibles et de l'état | État S3 AES256 + TLS imposé ; RDS chiffré au repos et en transit ; volumes EBS chiffrés |
| Rôles IAM au moindre privilège | Contraint par le Learner Lab : `LabInstanceProfile` imposé (limite documentée) |

**Défense en profondeur autour de la base** : réseau (sous-réseaux sans route Internet), pare-feu (`sg-db`), transport (SSL obligatoire), stockage (chiffré) et secret (géré par AWS).

**Durcissement des instances** : IMDSv2 obligatoire (protection contre le vol d'identifiants par SSRF), disque chiffré, aucune clé SSH.

**Limites connues** : HTTP seul en dev, faute de certificat ACM dans le lab (HTTPS activable par variable) ; profil IAM du lab plus large que nécessaire, à remplacer par un rôle dédié hors Learner Lab.


<div class="fig"><img src="captures/38-secret-rds.png" alt=""><p><b>Figure 8</b> — Secret des identifiants de la base, créé et géré par RDS dans Secrets Manager</p></div>

## 10. Pipeline CI/CD

### 10.1 Principe

Le pipeline est un workflow **GitHub Actions** (`.github/workflows/terraform.yml`). Aucune modification n'atteint AWS sans être formatée, validée, planifiée, relue et approuvée.

| Déclencheur | Étapes |
|---|---|
| Pull Request vers `main` | `terraform fmt -check`, `terraform validate` (bootstrap + 3 environnements), compilation de l'application, contrôle qu'aucun état ni secret n'est suivi par Git, **analyse de sécurité Checkov**, puis `plan` pour dev, test et prod ; chaque plan est publié en commentaire de la PR |
| Push sur `main` | mêmes contrôles et mêmes plans |
| Lancement manuel (`workflow_dispatch`) | `plan` de l'environnement choisi, puis `apply` ou `destroy` **du plan exact relu**, après approbation dans le GitHub Environment, puis **test de fumée** de l'application déployée |

<div class="fig"><img src="figures/fig-pipeline.png" alt=""><p><b>Figure 9</b> — Fonctionnement du pipeline CI/CD</p></div>

### 10.2 Garde-fous

- **Validation manuelle** : les GitHub Environments `test` et `prod` exigent l'approbation d'un relecteur avant tout `apply` ; `dev` est libre.
- **Plan relu = plan appliqué** : le fichier `tfplan` produit par le job `plan` est transmis comme artefact au job `apply`, qui applique ce fichier et rien d'autre.
- **Branche protégée** : `apply` et `destroy` ne sont autorisés que depuis `main`.
- **Production protégée** : la destruction de prod par le pipeline est refusée ; la base de prod a en plus une protection contre la suppression.
- **Un déploiement à la fois** par environnement (`concurrency`) et verrou d'état S3.
- **Analyse de sécurité bloquante** (Checkov) : aucun plan n'est produit tant qu'un contrôle échoue. Les résultats apparaissent aussi dans l'onglet *Security* du dépôt.
- **Déploiement vérifié** : après l'`apply`, le pipeline attend que `/health` réponde, vérifie que l'application joint la base et que les deux zones répondent ; sinon le déploiement est marqué en échec.

### 10.3 Analyse de sécurité du code

Checkov a analysé les 49 ressources : **101 contrôles réussis, 0 échec**. Le premier passage relevait 24 écarts, traités ainsi :

- **corrigés dans le code** : copie des tags vers les snapshots RDS, groupe de sécurité par défaut du VPC vidé (`aws_default_security_group`), nettoyage des envois incomplets dans le bucket d'état ;
- **acceptés avec une justification écrite dans le code** (`# checkov:skip=…`), visible dans le rapport du pipeline. Par exemple : rôles IAM nécessaires aux *flow logs* et au monitoring renforcé RDS (création interdite dans le Learner Lab), Multi-AZ et protection contre la suppression activés en prod seulement, HTTP accepté sur l'ALB public tant qu'aucun certificat n'est disponible.

| Écart accepté | Justification |
|---|---|
| Flow logs VPC, monitoring renforcé RDS, authentification IAM RDS | Nécessitent la création de rôles ou politiques IAM, interdite dans le Learner Lab |
| Multi-AZ et protection contre la suppression de la base | Activés en prod par variable ; désactivés en dev/test (coût, destruction rapide) |
| Port 80 ouvert sur l'ALB, HTTP entre l'ALB et les instances | Site public sans certificat ACM ; le saut ALB → instance reste dans les sous-réseaux privés |
| WAF, journaux d'accès de l'ALB | Hors du périmètre de l'énoncé ; listés en améliorations |
| Chiffrement du topic SNS | CloudWatch ne peut pas publier vers un topic chiffré par la clé gérée AWS ; messages sans donnée sensible |

<div class="fig"><img src="captures/39-pipeline-checkov.png" alt=""><p><b>Figure 10</b> — Pull Request #2 : contrôles, analyse de sécurité et plans des trois environnements réussis en 1 min 23 s</p></div>

<div class="fig"><img src="captures/40-checkov-justifications.png" alt=""><p><b>Figure 11</b> — Résumé du pipeline : écarts acceptés et leur justification, lue directement dans le code</p></div>

### 10.4 Gestion des secrets du pipeline

L'identité fédérée (OIDC) recommandée par l'énoncé suppose de créer un fournisseur d'identité et un rôle IAM, ce que le Learner Lab interdit. Conformément à l'alternative prévue (« stocker les secrets dans le coffre sécurisé de la plateforme CI/CD »), les identifiants temporaires du lab sont stockés dans les **GitHub Secrets** chiffrés (`AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`, `AWS_SESSION_TOKEN`). Ils n'apparaissent ni dans le code ni dans les journaux. Le script `scripts/set-github-secrets.ps1` les met à jour en une commande à chaque nouvelle session de lab.

### 10.5 Exécutions réalisées

| Exécution | Résultat |
|---|---|
| PR #1 `feat/ci-pipeline` → `main` | Contrôles déclenchés automatiquement ; `fmt + validate` réussi en 43 s ; plans des trois environnements lancés |
| Run #3, manuel, `prod` / `apply` | `fmt + validate` ✅ → `plan (prod)` ✅ `Plan: 42 to add` → **attente d'approbation** (« Review pending deployments ») → approuvé → `apply (prod)` ✅ en 18 min 23 s (durée totale 23 min 21 s) |
| Run #9, manuel, `dev` / `apply` (version finale) | `fmt + validate` ✅ · `security scan (Checkov)` ✅ · `plan (dev)` ✅ → `deploy` ✅ en 12 min 24 s (durée totale 13 min 44 s) ; test de fumée réussi : `/health` ok, base joignable en TLS, deux zones observées |
| Destruction de prod | Réalisée depuis le poste admin (le pipeline la refuse) : désactivation de la protection de la base, puis `terraform destroy` → `Destroy complete! Resources: 42 destroyed.` |

### 10.6 Captures du pipeline

<div class="fig"><img src="captures/11-pipeline-pr.png" alt=""><p><b>Figure 12</b> — Pull Request #1 : les contrôles se lancent automatiquement</p></div>

<div class="fig"><img src="captures/12-approbation.png" alt=""><p><b>Figure 13</b> — Approbation obligatoire avant le déploiement de prod (<em>Review pending deployments</em>)</p></div>

<div class="fig"><img src="captures/14-pipeline-succes.png" alt=""><p><b>Figure 14</b> — Run #3 terminé avec succès en 23 min 21 s</p></div>

<div class="fig"><img src="captures/41-pipeline-manuel-vert.png" alt=""><p><b>Figure 15</b> — Déploiement manuel de dev : contrôles, analyse Checkov, plan et déploiement tous réussis en 13 min 44 s</p></div>

<div class="fig"><img src="captures/42-deployed-verified.png" alt=""><p><b>Figure 16</b> — Test de fumée automatique : URL, version, santé, zones vues, base en TLS, groupe Auto Scaling et tableau de bord</p></div>

La durée de l'apply de prod s'explique par la base **Multi-AZ** : AWS crée l'instance principale puis une réplique synchrone dans la seconde zone avant de la déclarer disponible.

## 11. Application, déploiement blue/green et supervision

Trois évolutions ont été ajoutées après les tests initiaux, pour que l'infrastructure héberge une vraie application et puisse être démontrée en direct.

### 11.1 Application Cloud5 Live Ops

La page statique a été remplacée par une application Python (module `compute`, fichier `templates/app.py`), installée par le `user_data` comme service systemd. À chaque requête, elle :

- affiche l'instance, la zone et l'IP privée qui répondent ;
- **enregistre la requête dans RDS PostgreSQL** et affiche la flotte vue par la base (instance, zone, version, nombre de requêtes) ;
- représente chaque requête du navigateur par une case colorée selon l'instance : la répartition de charge devient visible en direct.

Le mot de passe de la base n'est ni dans le code ni dans le `user_data` : l'application le lit au démarrage dans **Secrets Manager** avec le rôle de l'instance, puis se connecte en **TLS** (`sslmode=require`, imposé côté serveur par `rds.force_ssl`). Le health check de l'ALB utilise désormais un chemin dédié, `/health`.

<div class="fig"><img src="captures/29-live-ops.png" alt=""><p><b>Figure 17</b> — Cloud5 Live Ops : requêtes réparties en alternance entre us-east-1a et us-east-1b, base connectée</p></div>

<div class="fig"><img src="captures/43-live-ops-pipeline.png" alt=""><p><b>Figure 18</b> — Application déployée par le pipeline : deux zones, base connectée, disponibilité 100 %</p></div>

### 11.2 Panne simulée depuis l'application

Le bouton « Simuler une panne » fait renvoyer des erreurs 503 à l'instance qui reçoit la requête, y compris sur `/health`. Le test de panne se fait ainsi en direct, depuis le navigateur.

| Heure | Événement |
|---|---|
| 15:12:30 | Panne simulée sur `i-0a2b6b39081fbdf5f` (us-east-1a) : quelques requêtes en échec |
| ~15:13 | L'ALB retire l'instance : tout le trafic passe par us-east-1b |
| 15:14:40 | L'Auto Scaling Group déclare l'instance défaillante et la termine |
| 15:14:42 | Nouvelle instance `i-01f6ead4199e083bf` lancée **2 s plus tard**, dans la même zone |
| ~15:16 | La nouvelle instance sert le trafic : répartition rétablie sur deux zones |

<div class="fig"><img src="captures/30-panne-en-cours.png" alt=""><p><b>Figure 19</b> — Pendant la panne : requêtes en échec (✕) puis une seule instance en service</p></div>

<div class="fig"><img src="captures/31-remplacement.png" alt=""><p><b>Figure 20</b> — Après remplacement : nouvelle instance en us-east-1a ; la base garde la trace des trois instances (disponibilité 95,1 %)</p></div>

<div class="box res">

**Interprétation.** Le service n'a jamais été interrompu et la reprise a été entièrement automatique : retrait par l'ALB, remplacement par l'ASG dans la zone touchée, retour à deux zones sans intervention humaine.

</div>

### 11.3 Déploiement blue/green sans interruption

La version de l'application (`app_version`) fait partie du `user_data`. La changer crée une nouvelle version du Launch Template.

Le mécanisme prévu au départ, l'*instance refresh*, est **refusé par une SCP du Learner Lab** (`autoscaling:StartInstanceRefresh`). Le déploiement a donc été conçu en **blue/green** avec les seules opérations autorisées :

1. le nom de l'Auto Scaling Group contient la version du Launch Template (`cloud5-dev-asg-v2`) ;
2. `create_before_destroy` : Terraform crée le nouveau groupe **avant** de supprimer l'ancien ;
3. `wait_for_elb_capacity` : Terraform attend que les nouvelles instances soient saines derrière l'ALB ;
4. seulement ensuite, l'ancien groupe est supprimé.

<div class="fig"><img src="captures/33-blue-green.png" alt=""><p><b>Figure 21</b> — Passage de v1 à v2 : quatre instances en parallèle, puis seules les instances v2 répondent</p></div>

<div class="box res">

**Interprétation.** Pendant le passage de v1 à v2, aucune requête n'a échoué (le compteur d'échecs est resté à 7, ceux du test de panne précédent) : le changement de version s'est fait sans interruption de service.

</div>

### 11.4 Supervision et alertes

Le module `monitoring` crée un tableau de bord CloudWatch et quatre alarmes reliées à un topic SNS. La panne simulée y est visible : la courbe des cibles saines passe de 2 à 1 pendant que celle des cibles en panne monte à 1, puis tout revient à la normale.

<div class="fig"><img src="captures/37-dashboard.png" alt=""><p><b>Figure 22</b> — Tableau de bord CloudWatch <code>cloud5-dev-overview</code> : la panne et la reprise sont visibles</p></div>

<div class="fig"><img src="captures/36-alarmes.png" alt=""><p><b>Figure 23</b> — Alarmes : <code>unhealthy-hosts</code> a réagi pendant la panne, puis tout est revenu à OK</p></div>

<div class="fig"><img src="captures/35-target-group.png" alt=""><p><b>Figure 24</b> — Target Group après le passage en v2 : deux cibles saines, une par zone, contrôlées sur <code>/health</code></p></div>

## 12. Tests et résultats

Les tests obligatoires ci-dessous ont été réalisés le 19 novembre avec la première version (page de démonstration statique), avant les évolutions de la section 11.

L'environnement dev a été déployé le 19 novembre 2026 : `Apply complete! Resources: 40 added, 0 changed, 0 destroyed.` (durée ≈ 12 min, dont 9 min 17 s pour RDS).

### 12.1 Santé des cibles du Load Balancer

<div class="fig"><img src="captures/04-target-group-sain.png" alt=""><p><b>Figure 25</b> — Juste après l'apply les cibles sont <em>unhealthy</em> (démarrage de nginx), puis <em>healthy</em></p></div>

<div class="box res">

**Interprétation.** Le passage de *unhealthy* à *healthy* correspond au temps de démarrage de l'instance et d'installation de nginx par le `user_data` (2 à 3 minutes). Les deux cibles sont ensuite saines, une par zone.

</div>

### 12.2 Accès à l'application Web

<div class="fig"><img src="captures/05-page-web.png" alt=""><p><b>Figure 26</b> — Page de démonstration servie par une instance privée, à travers l'ALB</p></div>

<div class="box res">

**Interprétation.** La page affiche l'environnement, l'identifiant de l'instance, sa zone, son IP privée (10.20.12.37) et « Database : reachable from the app tier » : la chaîne complète Internet → ALB → instance → base fonctionne.

</div>

### 12.3 Répartition de charge

```powershell
1..20 | ForEach-Object {
  $page = curl.exe -s $url
  $id = [regex]::Match($page, 'i-[0-9a-f]+').Value
  $az = [regex]::Match($page, 'us-east-1[a-z]').Value
  "$id $az"
} | Group-Object | Select-Object Count, Name
```

<div class="fig"><img src="captures/06-repartition.png" alt=""><p><b>Figure 27</b> — 20 requêtes : 10 servies en us-east-1a, 10 en us-east-1b</p></div>

<div class="box res">

**Interprétation.** La répartition est parfaitement équilibrée (algorithme *round robin* de l'ALB) et couvre les deux zones de disponibilité.

</div>

### 12.4 Test de panne

**Manipulation.** Une boucle interroge l'ALB toutes les 2 secondes pendant 4 minutes et note l'instance qui répond ; pendant ce temps, l'instance `i-02de581134b821099` (us-east-1a) est arrêtée.

```powershell
$end = (Get-Date).AddMinutes(4)
while ((Get-Date) -lt $end) {
  $page = curl.exe -s -m 3 $url
  if ($page) { $ok++ } else { $ko++ }
  Start-Sleep 2
}
aws autoscaling describe-scaling-activities --auto-scaling-group-name cloud5-dev-asg --max-items 3
```

<div class="fig"><img src="captures/07-panne.png" alt=""><p><b>Figure 28</b> — Sondage pendant la panne, puis historique de l'Auto Scaling Group</p></div>

| Heure (UTC) | Activité de l'Auto Scaling Group |
|---|---|
| 15:24:54 | *Terminating EC2 instance: i-02de581134b821099* |
| 15:24:56 | *Launching a new EC2 instance: i-08b06f4b90e96fa06* |

<div class="fig"><img src="figures/chart-tests.png" alt=""><p><b>Figure 29</b> — Disponibilité pendant la panne et équilibre de la répartition</p></div>

<div class="box res">

**Interprétation.** 100 requêtes sur 104 ont été servies (≈ 96 %). Les 4 échecs se situent dans la fenêtre de détection du health check (2 échecs × 15 s ≈ 30 s), pendant laquelle l'ALB envoie encore du trafic à l'instance arrêtée. L'ASG a lancé la remplaçante **2 secondes** après l'avoir déclarée défaillante, dans la même zone.

</div>

<div class="box warn">

**Amélioration.** Un health check toutes les 5 s réduirait la fenêtre de détection à environ 10 s.

</div>

### 12.5 Auto Scaling

<div class="fig"><img src="captures/08-autoscaling.png" alt=""><p><b>Figure 30</b> — Passage de 2 à 3 instances <em>InService</em> et <em>Healthy</em></p></div>

<div class="box res">

**Interprétation.** La troisième instance est *InService* en ≈ 35 s, placée par l'ASG pour équilibrer les zones. La capacité a ensuite été ramenée à 2. En fonctionnement normal, c'est la politique de suivi de cible (CPU 50 %) qui ajuste ce nombre.

</div>

### 12.6 Sécurité de la base de données

```powershell
Resolve-DnsName $db -Type A
Test-NetConnection $db -Port 5432
aws rds describe-db-instances --db-instance-identifier cloud5-dev-db `
  --query "DBInstances[0].{Public:PubliclyAccessible,Encrypted:StorageEncrypted}"
```

<div class="fig"><img src="captures/09-securite-db.png" alt=""><p><b>Figure 31</b> — IP privée 10.20.21.241, <code>TcpTestSucceeded : False</code>, <code>Public : false</code>, <code>Encrypted : true</code></p></div>

<div class="box res">

**Interprétation.** Le nom DNS de la base résout vers une adresse privée du sous-réseau DB A : elle n'a pas d'adresse publique. La connexion depuis le poste échoue, alors que la page Web confirme que le niveau applicatif, lui, l'atteint. La base est donc isolée et chiffrée.

</div>

### 12.7 Destruction

<div class="fig"><img src="captures/10-destroy-dev.png" alt=""><p><b>Figure 32</b> — <em>Destroy complete! Resources: 40 destroyed.</em></p></div>

<div class="box res">

**Interprétation.** Les 40 ressources ont été supprimées dans l'ordre inverse des dépendances ; seul le bucket d'état, géré à part, est conservé. L'environnement est reproductible à l'identique par un nouvel `apply`.

</div>

## 13. Estimation des coûts

Ressources générant des coûts et estimation pour l'environnement dev fonctionnant en continu (tarifs à la demande `us-east-1`, ordre de grandeur, à confirmer avec AWS Pricing Calculator) :

<div class="fig"><img src="figures/chart-couts.png" alt=""><p><b>Figure 33</b> — Répartition du coût mensuel estimé de dev</p></div>

<div class="box warn">

**À retenir.** Une session de démonstration de 2 heures coûte environ 0,25 $. La NAT Gateway et l'ALB sont facturés même sans trafic : c'est pourquoi **l'environnement est détruit dès la fin de chaque démonstration**.

</div>

Pour la cible prod (NAT par zone, 2 × t3.small, RDS db.t3.small Multi-AZ), l'estimation est d'environ 215 $/mois, le poste principal étant les deux NAT Gateways.

## 14. Difficultés rencontrées et solutions

| Difficulté | Cause | Solution |
|---|---|---|
| Échec de lecture du bucket d'état | SCP du Learner Lab sur `GetBucketObjectLockConfiguration` | Bucket référencé par source de données, durcissement géré par Terraform, `state rm` de l'entrée orpheline |
| Même problème pour le bucket projet | Même SCP | Bucket déclaré dans une pile CloudFormation orchestrée par Terraform |
| Site injoignable dans le navigateur alors que les cibles étaient saines | Le navigateur (Brave) forçait HTTPS, non exposé en dev | Test validé avec `curl` puis dans un autre navigateur en `http://` |
| Pas d'OIDC pour GitHub Actions | Création de rôles IAM interdite | GitHub Secrets chiffrés + script de mise à jour à chaque session |
| `fmt -check` en échec sur test et prod | Fichiers copiés par PowerShell avec un encodage Windows | `terraform fmt -recursive` avant commit ; le pipeline bloque désormais ce cas |
| Destruction de prod bloquée | Protection contre la suppression de la base (voulue) | Désactivation explicite de la protection, puis `destroy` depuis le poste admin |
| 24 écarts relevés par Checkov | Bonnes pratiques non appliquées ou impossibles dans le Learner Lab | 3 corrigés dans le code, les autres acceptés avec une justification écrite ; analyse désormais bloquante |
| `StartInstanceRefresh` refusé | SCP du Learner Lab sur l'Auto Scaling | Déploiement blue/green : nouvel ASG nommé par version, `create_before_destroy`, `wait_for_elb_capacity` |

## 15. Améliorations possibles

- **Identité fédérée OIDC** pour GitHub Actions et rôles IAM dédiés au moindre privilège, hors Learner Lab.
- **HTTPS** avec un certificat ACM (déjà prévu par la variable `certificate_arn`).
- **Health check plus rapide** (intervalle de 5 s) pour réduire la fenêtre de détection d'une panne de ~30 s à ~10 s.
- **Journaux** : *flow logs* du VPC et journaux d'accès de l'ALB vers S3, export des journaux PostgreSQL vers CloudWatch.
- **WAF** devant l'ALB public.
- **Image d'application pré-construite** (AMI ou conteneur) pour réduire le temps de démarrage d'une instance de ~2 min à quelques secondes.

## 16. Conclusion

Le projet a permis de construire une infrastructure Web hautement disponible entièrement décrite en code : sept modules réutilisables, un état distant chiffré, versionné et verrouillé, et un environnement dev reproductible déployé en une seule commande (40 ressources).

Les neuf tests obligatoires ont tous été validés : format, validation, plan, accès Web, répartition équilibrée sur deux zones, continuité de service et remplacement automatique après une panne, adaptation de la capacité, isolement de la base de données vis-à-vis d'Internet, et destruction complète des 40 ressources.

Le pipeline CI/CD GitHub Actions garantit que chaque modification est formatée, validée et planifiée automatiquement, et que les déploiements de test et de prod n'ont lieu qu'après une approbation explicite. Il a été démontré de bout en bout par le déploiement complet de la production (42 ressources), suivi de sa destruction.

L'infrastructure héberge enfin une vraie application connectée à la base, déployable en blue/green sans interruption et supervisée par CloudWatch avec alertes : la haute disponibilité se démontre en direct, depuis un navigateur.

Les contraintes du Learner Lab (région, IAM, SCP sur S3 et sur l'Auto Scaling, identifiants temporaires) ont imposé des adaptations, toutes documentées, sans renoncer à l'approche « tout en code ».

### 16.1 Bilan des objectifs

| Objectif pédagogique | Atteint | Preuve |
|---|---|---|
| Architecture Cloud fiable et sécurisée | ✅ | Sections 4 et 9, tests 12.4 et 12.6, démonstration 11.2 |
| Modules Terraform réutilisables | ✅ | Section 7 : 7 modules utilisés par 3 environnements |
| Plusieurs environnements à états séparés | ✅ | Section 8 : clés `dev/`, `test/`, `prod/` |
| Backend distant | ✅ | Section 6 : S3 chiffré, versionné, verrouillé |
| Secrets hors du dépôt | ✅ | Secrets Manager, GitHub Secrets, contrôle automatique dans le pipeline |
| Tester, documenter, présenter | ✅ | Sections 11 et 12, README des modules, ce compte rendu |
