# Module `monitoring`

Supervision de l'environnement : tableau de bord CloudWatch, alarmes et notifications par e-mail.

- **Tableau de bord** `<prefix>-overview` : requêtes de l'ALB, cibles saines / en panne, instances en service de l'ASG, codes HTTP 2xx / 5xx, CPU du tier web (avec la cible de scaling) et CPU / connexions de la base.
- **Alarmes** :
  - `unhealthy-hosts` : au moins une instance échoue au health check de l'ALB ;
  - `target-5xx` : plus de 5 erreurs serveur par minute ;
  - `web-cpu-high` et `db-cpu-high` : CPU moyen au-dessus de `cpu_alarm_threshold` (80 %).
- **Notifications** : topic SNS `<prefix>-alerts`. Si `alert_email` est renseigné, une souscription e-mail est créée ; AWS envoie un lien de confirmation à cliquer une fois.

## Exemple

```hcl
module "monitoring" {
  source                  = "../../modules/monitoring"
  name_prefix             = "cloud5-dev"
  alb_arn_suffix          = module.load_balancer.alb_arn_suffix
  target_group_arn_suffix = module.load_balancer.target_group_arn_suffix
  asg_name                = module.compute.asg_name
  db_identifier           = module.database.db_identifier
  alert_email             = "moi@example.com"
}
```

## Entrées

| Nom | Type | Défaut | Description |
|---|---|---|---|
| name_prefix | string | - | Préfixe `<projet>-<env>` |
| alb_arn_suffix / target_group_arn_suffix | string | - | Identifiants CloudWatch de l'ALB et du Target Group |
| asg_name | string | - | Auto Scaling Group surveillé |
| db_identifier | string | - | Instance RDS surveillée |
| alert_email | string | "" | Destinataire des alarmes (vide = aucun) |
| cpu_alarm_threshold | number | 80 | Seuil CPU (%) des alarmes |
| tags | map(string) | {} | Tags |

## Sorties

`dashboard_url`, `alerts_topic_arn`.
