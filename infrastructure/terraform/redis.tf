# =============================================================================
# Sentinel AI — Managed Redis 7 with TLS + AUTH + noeviction (ElastiCache)
# =============================================================================
# Cluster Mode is disabled so Celery broker (db 0) and result backend (db 1)
# continue operating cleanly over rediss:// with ssl_cert_reqs=required.
# =============================================================================

resource "aws_elasticache_subnet_group" "prod" {
  name       = "sentinel-prod-redis-subnet-group"
  subnet_ids = aws_subnet.private_data[*].id
}

resource "aws_elasticache_parameter_group" "redis7" {
  name   = "sentinel-prod-redis7-noeviction"
  family = "redis7"

  parameter {
    name  = "maxmemory-policy"
    value = "noeviction"
  }
  parameter {
    name  = "timeout"
    value = "300"
  }
  parameter {
    name  = "tcp-keepalive"
    value = "60"
  }
}

# Auth token generated externally and stored in AWS Secrets Manager (`sentinel/prod/redis`)
data "aws_secretsmanager_secret_version" "redis_auth" {
  secret_id = aws_secretsmanager_secret.redis.id
}

resource "aws_elasticache_replication_group" "prod" {
  replication_group_id = "sentinel-prod-redis"
  description          = "Sentinel AI production Redis 7 TLS store (Celery, JTI revocation, rate limits, cache)"

  engine               = "redis"
  engine_version       = "7.1"
  node_type            = var.redis_node_type
  port                 = 6379
  parameter_group_name = aws_elasticache_parameter_group.redis7.name
  subnet_group_name    = aws_elasticache_subnet_group.prod.name
  security_group_ids   = [aws_security_group.data.id]

  num_cache_clusters         = var.sizing_tier == "ha" ? 2 : 1
  automatic_failover_enabled = var.sizing_tier == "ha"
  multi_az_enabled           = var.sizing_tier == "ha"

  at_rest_encryption_enabled = true
  kms_key_id                 = aws_kms_key.prod.arn
  transit_encryption_enabled = true
  transit_encryption_mode    = "required"
  auth_token                 = jsondecode(data.aws_secretsmanager_secret_version.redis_auth.secret_string)["redis_password"]

  snapshot_retention_limit = var.redis_snapshot_retention_days
  snapshot_window          = "02:00-03:00"
  maintenance_window       = "sun:05:30-sun:06:30"

  lifecycle {
    ignore_changes = [auth_token]
  }

  tags = { Name = "sentinel-prod-redis" }
}
