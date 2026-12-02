# The DB can only live in the private, isolated DB subnets (no Internet route)
resource "aws_db_subnet_group" "this" {
  name        = "${var.name_prefix}-db-subnets"
  description = "Private database subnets of ${var.name_prefix}"
  subnet_ids  = var.db_subnet_ids
  tags        = merge(var.tags, { Name = "${var.name_prefix}-db-subnets" })
}

resource "aws_db_parameter_group" "this" {
  name        = "${var.name_prefix}-pg${var.engine_version}"
  family      = "postgres${var.engine_version}"
  description = "PostgreSQL parameters of ${var.name_prefix}"

  # Encryption in transit: unencrypted client connections are rejected
  parameter {
    name  = "rds.force_ssl"
    value = "1"
  }

  # Audit trail of every connection attempt
  parameter {
    name  = "log_connections"
    value = "1"
  }

  tags = var.tags
}

resource "aws_db_instance" "this" {
  # checkov:skip=CKV_AWS_118: enhanced monitoring needs an IAM monitoring role; role creation is blocked in the Learner Lab
  # checkov:skip=CKV_AWS_161: IAM DB auth needs IAM policies (blocked in the Learner Lab); credentials come from Secrets Manager
  # checkov:skip=CKV_AWS_157: Multi-AZ is enabled in prod through var.multi_az; off in dev/test for cost
  # checkov:skip=CKV_AWS_293: deletion protection is enabled in prod through var.deletion_protection
  # checkov:skip=CKV_AWS_353: Performance Insights is not offered on the db.t3.micro class used in dev/test
  # checkov:skip=CKV_AWS_129: connections are logged by the parameter group; CloudWatch log export listed as an improvement
  identifier     = "${var.name_prefix}-db"
  engine         = "postgres"
  engine_version = var.engine_version
  instance_class = var.instance_class

  allocated_storage = var.allocated_storage
  storage_type      = "gp3"
  storage_encrypted = true # encryption at rest (KMS)

  db_name  = var.db_name
  username = var.master_username
  # RDS generates the password and stores it in Secrets Manager:
  # it never exists in Git, in tfvars, or in the Terraform state.
  manage_master_user_password = true

  db_subnet_group_name   = aws_db_subnet_group.this.name
  vpc_security_group_ids = [var.db_sg_id]
  parameter_group_name   = aws_db_parameter_group.this.name
  publicly_accessible    = false # no public IP, ever
  multi_az               = var.multi_az

  backup_retention_period    = var.backup_retention_period
  copy_tags_to_snapshot      = true
  auto_minor_version_upgrade = true
  apply_immediately          = true

  deletion_protection       = var.deletion_protection
  skip_final_snapshot       = !var.deletion_protection # dev/test: fast destroy; prod: final snapshot
  final_snapshot_identifier = var.deletion_protection ? "${var.name_prefix}-db-final" : null

  tags = merge(var.tags, { Name = "${var.name_prefix}-db" })
}
