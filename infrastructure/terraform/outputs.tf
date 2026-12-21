# =============================================================================
# Sentinel AI — Terraform Outputs (Non-Sensitive Infrastructure Metadata)
# =============================================================================

output "vpc_id" {
  value = aws_vpc.prod.id
}

output "postgres_endpoint" {
  description = "Managed PostgreSQL 16 + pgvector endpoint (private VPC only)."
  value       = aws_db_instance.prod.endpoint
}

output "redis_primary_endpoint" {
  description = "Managed Redis 7 TLS primary endpoint (private VPC only)."
  value       = aws_elasticache_replication_group.prod.primary_endpoint_address
}

output "efs_file_system_id" {
  value = aws_efs_file_system.storage.id
}

output "backup_s3_bucket" {
  value = aws_s3_bucket.backups.id
}

output "kms_key_arn" {
  value = aws_kms_key.prod.arn
}

output "alb_dns_name" {
  value = aws_lb.prod.dns_name
}
