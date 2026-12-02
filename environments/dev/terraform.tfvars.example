# Non-sensitive values only. No secret ever goes in this file.
project_name = "cloud5"
environment  = "dev"
owner        = "rayen-mabrouk"

vpc_cidr = "10.20.0.0/16"
nat_mode = "single"

instance_type    = "t3.micro"
min_size         = 2
max_size         = 4
desired_capacity = 2

db_instance_class      = "db.t3.micro"
db_multi_az            = false
db_deletion_protection = false

# Web app: change the version to trigger a rolling deployment
app_version = "v1"

# Alarms by e-mail (confirm the link AWS sends); empty = no e-mail
alert_email = ""
