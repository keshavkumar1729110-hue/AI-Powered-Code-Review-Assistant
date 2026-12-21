# =============================================================================
# Sentinel AI — KMS Encryption, Shared EFS Storage & Encrypted S3 Backups
# =============================================================================

data "aws_caller_identity" "current" {}

resource "aws_kms_key" "prod" {
  description             = "Sentinel AI production CMK for RDS, Redis, EFS, S3 backups, Secrets, and Logs"
  deletion_window_in_days = 30
  enable_key_rotation     = true

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Sid       = "EnableRootPermissions"
        Effect    = "Allow"
        Principal = { AWS = "arn:aws:iam::${data.aws_caller_identity.current.account_id}:root" }
        Action    = "kms:*"
        Resource  = "*"
      },
      {
        Sid       = "AllowCloudWatchLogs"
        Effect    = "Allow"
        Principal = { Service = "logs.${var.aws_region}.amazonaws.com" }
        Action    = ["kms:Encrypt*", "kms:Decrypt*", "kms:ReEncrypt*", "kms:GenerateDataKey*", "kms:Describe*"]
        Resource  = "*"
      }
    ]
  })
}

resource "aws_kms_alias" "prod" {
  name          = "alias/sentinel-prod-cmk"
  target_key_id = aws_kms_key.prod.key_id
}

# --- Encrypted Shared Storage (/app/storage & /sandbox_scratch) ---
resource "aws_efs_file_system" "storage" {
  creation_token = "sentinel-prod-storage"
  encrypted      = true
  kms_key_id     = aws_kms_key.prod.arn
  throughput_mode = "elastic"

  lifecycle_policy {
    transition_to_ia = "AFTER_30_DAYS"
  }

  tags = { Name = "sentinel-prod-efs" }
}

resource "aws_efs_mount_target" "storage" {
  count           = 2
  file_system_id  = aws_efs_file_system.storage.id
  subnet_id       = aws_subnet.private_data[count.index].id
  security_groups = [aws_security_group.data.id]
}

resource "aws_efs_access_point" "app_storage" {
  file_system_id = aws_efs_file_system.storage.id
  posix_user {
    gid = 1000
    uid = 1000
  }
  root_directory {
    path = "/app_storage"
    creation_info {
      owner_gid   = 1000
      owner_uid   = 1000
      permissions = "0750"
    }
  }
  tags = { Name = "sentinel-prod-app-storage-ap" }
}

resource "aws_efs_access_point" "sandbox_scratch" {
  file_system_id = aws_efs_file_system.storage.id
  posix_user {
    gid = 1000
    uid = 1000
  }
  root_directory {
    path = "/sandbox_scratch"
    creation_info {
      owner_gid   = 1000
      owner_uid   = 1000
      permissions = "0750"
    }
  }
  tags = { Name = "sentinel-prod-sandbox-scratch-ap" }
}

# --- Encrypted Offsite Backup Bucket (PostgreSQL dumps, WAL, storage snapshots) ---
resource "aws_s3_bucket" "backups" {
  bucket = "sentinel-prod-backups-${data.aws_caller_identity.current.account_id}-${var.aws_region}"
  tags   = { Name = "sentinel-prod-backups" }
}

resource "aws_s3_bucket_public_access_block" "backups" {
  bucket                  = aws_s3_bucket.backups.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_versioning" "backups" {
  bucket = aws_s3_bucket.backups.id
  versioning_configuration {
    status = "Enabled"
  }
}

resource "aws_s3_bucket_server_side_encryption_configuration" "backups" {
  bucket = aws_s3_bucket.backups.id
  rule {
    apply_server_side_encryption_by_default {
      kms_master_key_id = aws_kms_key.prod.arn
      sse_algorithm     = "aws:kms"
    }
    bucket_key_enabled = true
  }
}

resource "aws_s3_bucket_lifecycle_configuration" "backups" {
  bucket = aws_s3_bucket.backups.id

  rule {
    id     = "postgres-wal-and-dumps-retention"
    status = "Enabled"

    filter { prefix = "postgres/" }

    transition {
      days          = 30
      storage_class = "STANDARD_IA"
    }
    transition {
      days          = 90
      storage_class = "GLACIER"
    }
    expiration {
      days = 365
    }
    noncurrent_version_expiration {
      noncurrent_days = var.backup_noncurrent_retention_days
    }
  }

  rule {
    id     = "storage-snapshots-retention"
    status = "Enabled"

    filter { prefix = "storage/" }

    transition {
      days          = 30
      storage_class = "STANDARD_IA"
    }
    expiration {
      days = 180
    }
  }
}

# Enforce TLS-only transport to backup bucket
resource "aws_s3_bucket_policy" "backups_tls_only" {
  bucket = aws_s3_bucket.backups.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Sid       = "DenyInsecureTransport"
      Effect    = "Deny"
      Principal = "*"
      Action    = "s3:*"
      Resource  = [aws_s3_bucket.backups.arn, "${aws_s3_bucket.backups.arn}/*"]
      Condition = {
        Bool = { "aws:SecureTransport" = "false" }
      }
    }]
  })
}
