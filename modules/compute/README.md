# Module `compute`

Launch Template, Auto Scaling Group multi-AZ, politique de scaling CPU et application web **Cloud5 Live Ops**.

- **AMI** : dernière Amazon Linux 2023, résolue via le paramètre SSM public (aucun ID codé en dur).
- **Application** (`templates/app.py`, Python) : installée par le `user_data` comme service systemd sur le port 80. Elle affiche en direct l'instance et la zone qui répondent, enregistre chaque requête dans RDS PostgreSQL et montre la flotte vue par la base. Elle expose :
  - `/health` : health check de l'ALB (503 pendant une panne simulée) ;
  - `/api/state` : état de l'instance et de la base (JSON) ;
  - `POST /api/fail` : simule une panne de l'instance qui reçoit la requête, pour démontrer le retrait par l'ALB et le remplacement par l'ASG ;
  - `POST /api/stress` : charge CPU de 5 minutes, pour démontrer le scaling.
- **Secret de la base** : le mot de passe n'est ni dans le code, ni dans le `user_data`. L'application le lit au démarrage dans Secrets Manager avec le rôle de l'instance, puis se connecte en TLS (`sslmode=require`).
- **Déploiement blue/green sans interruption** : `app_version` fait partie du `user_data`. La changer crée une nouvelle version du Launch Template, et le nom de l'ASG contient cette version : Terraform crée un **nouvel** Auto Scaling Group (`create_before_destroy`), attend que ses instances soient saines derrière l'ALB (`wait_for_elb_capacity`), puis supprime l'ancien. Le Learner Lab interdit `autoscaling:StartInstanceRefresh`, d'où ce choix.
- **Durcissement** : IMDSv2 obligatoire, volume racine gp3 chiffré, aucune clé SSH.
- **Profil IAM** : `LabInstanceProfile` (le Learner Lab interdit la création de rôles).
- **ASG** : `health_check_type = "ELB"`, métriques de groupe à la minute pour le tableau de bord.
- **Scaling** : target tracking sur `ASGAverageCPUUtilization` (`cpu_target`, 50 % par défaut).
- `desired_capacity` est ignoré après création : la capacité appartient ensuite à la politique de scaling et aux tests.

## Exemple

```hcl
module "compute" {
  source            = "../../modules/compute"
  name_prefix       = "cloud5-dev"
  project_name      = "cloud5"
  environment       = "dev"
  app_version       = "v1"
  app_subnet_ids    = module.network.app_subnet_ids
  app_sg_id         = module.security.app_sg_id
  target_group_arns = [module.load_balancer.target_group_arn]
  db_host           = module.database.db_address
  db_name           = module.database.db_name
  db_secret_arn     = module.database.master_user_secret_arn
}
```

## Entrées

| Nom | Type | Défaut | Description |
|---|---|---|---|
| name_prefix | string | - | Préfixe `<projet>-<env>` |
| project_name / environment | string | - | Affichés par l'application |
| app_version | string | v1 | Version de l'application ; la changer déclenche un déploiement progressif |
| app_subnet_ids | list(string) | - | Sous-réseaux privés app (≥ 2) |
| app_sg_id | string | - | SG applicatif |
| instance_profile_name | string | LabInstanceProfile | Profil IAM |
| target_group_arns | list(string) | - | Target Groups de l'ALB |
| instance_type | string | t3.micro | Type d'instance |
| min_size / max_size / desired_capacity | number | 2 / 4 / 2 | Capacité |
| cpu_target | number | 50 | Cible CPU (%) |
| db_host / db_port / db_name | string / number / string | "" / 5432 / appdb | Connexion à la base |
| db_secret_arn | string | "" | Secret Secrets Manager des identifiants |
| tags | map(string) | {} | Tags des instances et volumes |

## Sorties

`asg_name`, `launch_template_id`, `ami_id`, `app_version`.
