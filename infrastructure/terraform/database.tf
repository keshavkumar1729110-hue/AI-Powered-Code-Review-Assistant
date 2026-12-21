# =============================================================================
# Sentinel AI — Managed PostgreSQL 16 + pgvector (Amazon RDS)
# =============================================================================
# Least-privilege DB accounts (`sentinel_app` vs `sentinel_migrator`) must be
# bootstrapped via infrastructure/database/prod-bootstrap.sql once provisioned.
# =============================================================================

resource "aws_db_subnet_group" "prod" {
  name       = "sentinel-prod-pg-subnet-group"
  subnet_ids = aws_subnet.private_data[*].id
  tags       = { Name = "sentinel-prod-pg-subnet-group" }
}

resource "aws_db_parameter_group" "pg16" {
  name   = "sentinel-prod-pg16-pgvector"
  family = "postgres16"

  parameter {
    name  = "rds.force_ssl"
    value = "1"
  }
  parameter {
    name  = "password_encryption"
    value = "scram-sha-256"
  }
  parameter {
    name         = "shared_preload_libraries"
    value        = "pg_stat_statements"
    apply_method = "pending-reboot"
  }
  parameter {
    name  = "statement_timeout"
    value = "30000" # 30s
  }
  parameter {
    name  = "lock_timeout"
    value = "5000" # 5s
  }
  parameter {
    name  = "idle_in_transaction_session_timeout"
    value = "60000" # 60s
  }
  parameter {
    name  = "log_min_duration_statement"
    value = "500"
  }
  parameter {
    name  = "log_connections"
    value = "1"
  }
  parameter {
    name  = "log_disconnections"
    value = "1"
  }
  parameter {
    name  = "log_lock_waits"
    value = "1"
  }
}

resource "aws_db_instance" "prod" {
  identifier     = "sentinel-prod-postgres"
  engine         = "postgres"
  engine_version = "16.6"
  instance_class = var.db_instance_class

  db_name                     = var.db_name
  username                    = "postgres"
  manage_master_user_password = true
  master_user_secret_kms_key_id = aws_kms_key.prod.arn

  allocated_storage     = var.db_allocated_storage_gb
  max_allocated_storage = var.db_max_allocated_storage_gb
  storage_type          = "gp3"
  storage_encrypted     = true
  kms_key_id            = aws_kms_key.prod.arn

  multi_az               = var.sizing_tier == "ha"
  db_subnet_group_name   = aws_db_subnet_group.prod.name
  vpc_security_group_ids = [aws_security_group.data.id]
  parameter_group_name   = aws_db_parameter_group.pg16.name
  publicly_accessible    = false

  # Continuous PITR & Automated Backups
  backup_retention_period        = var.db_backup_retention_days
  backup_window                  = "03:00-04:00"
  maintenance_window             = "sun:04:30-sun:05:30"
  copy_tags_to_snapshot          = true
  deletion_protection            = true
  skip_final_snapshot            = false
  final_snapshot_identifier      = "sentinel-prod-postgres-final"
  enabled_cloudwatch_logs_exports = ["postgresql", "upgrade"]

  performance_insights_enabled          = true
  performance_insights_kms_key_id       = aws_kms_key.prod.arn
  performance_insights_retention_period = 7

  tags = { Name = "sentinel-prod-postgres" }
}
