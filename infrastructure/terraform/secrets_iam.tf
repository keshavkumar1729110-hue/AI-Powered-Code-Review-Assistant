# =============================================================================
# Sentinel AI — Secrets Manager Shells & Least-Privilege IAM Roles
# =============================================================================
# Secret values are NEVER stored in Terraform or VCS. Populate secret versions
# securely out-of-band via AWS CLI/Console/Vault after explicit approval.
# =============================================================================

resource "aws_secretsmanager_secret" "app" {
  name                    = "sentinel/prod/app"
  description             = "Sentinel AI production JWT_SECRET_KEY, CORS_ORIGINS, SENTRY_DSN"
  kms_key_id              = aws_kms_key.prod.arn
  recovery_window_in_days = 30
}

resource "aws_secretsmanager_secret" "db_app" {
  name                    = "sentinel/prod/db-app"
  description             = "Least-privilege sentinel_app DATABASE_URL (NOSUPERUSER NOBYPASSRLS)"
  kms_key_id              = aws_kms_key.prod.arn
  recovery_window_in_days = 30
}

resource "aws_secretsmanager_secret" "db_migrator" {
  name                    = "sentinel/prod/db-migrator"
  description             = "Privileged sentinel_migrator MIGRATION_DATABASE_URL (migrate job ONLY)"
  kms_key_id              = aws_kms_key.prod.arn
  recovery_window_in_days = 30
}

resource "aws_secretsmanager_secret" "redis" {
  name                    = "sentinel/prod/redis"
  description             = "Sentinel AI production Redis AUTH password and rediss:// URLs"
  kms_key_id              = aws_kms_key.prod.arn
  recovery_window_in_days = 30
}

resource "aws_secretsmanager_secret" "integrations" {
  name                    = "sentinel/prod/integrations"
  description             = "Production LLM_API_KEY and GitHub App/OAuth/Webhook secrets"
  kms_key_id              = aws_kms_key.prod.arn
  recovery_window_in_days = 30
}

resource "aws_secretsmanager_secret" "sandbox_certs" {
  name                    = "sentinel/prod/sandbox-mtls-certs"
  description             = "Internal CA and client/server mTLS certs for sandbox-proxy"
  kms_key_id              = aws_kms_key.prod.arn
  recovery_window_in_days = 30
}

# --- IAM Role: Runtime App & Worker (CANNOT read db-migrator secret) ---
resource "aws_iam_role" "app_runtime" {
  name = "sentinel-prod-app-runtime-role"
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Principal = { Service = "ec2.amazonaws.com" }
      Action    = "sts:AssumeRole"
    }]
  })
}

resource "aws_iam_role_policy" "app_runtime_secrets" {
  name = "sentinel-prod-app-runtime-secrets"
  role = aws_iam_role.app_runtime.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Sid    = "ReadRuntimeSecretsOnly"
        Effect = "Allow"
        Action = ["secretsmanager:GetSecretValue", "secretsmanager:DescribeSecret"]
        Resource = [
          aws_secretsmanager_secret.app.arn,
          aws_secretsmanager_secret.db_app.arn,
          aws_secretsmanager_secret.redis.arn,
          aws_secretsmanager_secret.integrations.arn,
          aws_secretsmanager_secret.sandbox_certs.arn,
        ]
      },
      {
        Sid      = "DecryptWithProdCMK"
        Effect   = "Allow"
        Action   = ["kms:Decrypt", "kms:GenerateDataKey"]
        Resource = [aws_kms_key.prod.arn]
      },
      {
        Sid      = "PullPrivateImages"
        Effect   = "Allow"
        Action   = ["ecr:GetAuthorizationToken", "ecr:BatchGetImage", "ecr:GetDownloadUrlForLayer"]
        Resource = "*"
      }
    ]
  })
}

resource "aws_iam_role_policy_attachment" "app_ssm" {
  role       = aws_iam_role.app_runtime.name
  policy_arn = "arn:aws:iam::aws:policy/AmazonSSMManagedInstanceCore"
}

resource "aws_iam_instance_profile" "app_runtime" {
  name = "sentinel-prod-app-runtime-profile"
  role = aws_iam_role.app_runtime.name
}

# --- IAM Role: Dedicated Sandbox Host (NO DB/Redis/LLM/GitHub secrets!) ---
resource "aws_iam_role" "sandbox_host" {
  name = "sentinel-prod-sandbox-host-role"
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Principal = { Service = "ec2.amazonaws.com" }
      Action    = "sts:AssumeRole"
    }]
  })
}

resource "aws_iam_role_policy" "sandbox_host_minimal" {
  name = "sentinel-prod-sandbox-host-minimal"
  role = aws_iam_role.sandbox_host.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Sid      = "ReadSandboxProxyCertsOnly"
        Effect   = "Allow"
        Action   = ["secretsmanager:GetSecretValue"]
        Resource = [aws_secretsmanager_secret.sandbox_certs.arn]
      },
      {
        Sid      = "DecryptSandboxCerts"
        Effect   = "Allow"
        Action   = ["kms:Decrypt"]
        Resource = [aws_kms_key.prod.arn]
      },
      {
        Sid      = "PullSandboxImagesOnly"
        Effect   = "Allow"
        Action   = ["ecr:GetAuthorizationToken", "ecr:BatchGetImage", "ecr:GetDownloadUrlForLayer"]
        Resource = "*"
      }
    ]
  })
}

resource "aws_iam_role_policy_attachment" "sandbox_ssm" {
  role       = aws_iam_role.sandbox_host.name
  policy_arn = "arn:aws:iam::aws:policy/AmazonSSMManagedInstanceCore"
}

resource "aws_iam_instance_profile" "sandbox_host" {
  name = "sentinel-prod-sandbox-host-profile"
  role = aws_iam_role.sandbox_host.name
}

# --- IAM Role: Backup & Migration Runner ---
resource "aws_iam_role" "ops_backup_migrate" {
  name = "sentinel-prod-ops-backup-migrate-role"
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Principal = { Service = "ec2.amazonaws.com" }
      Action    = "sts:AssumeRole"
    }]
  })
}

resource "aws_iam_role_policy" "ops_backup_migrate" {
  name = "sentinel-prod-ops-backup-migrate-policy"
  role = aws_iam_role.ops_backup_migrate.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Sid      = "ReadMigratorSecret"
        Effect   = "Allow"
        Action   = ["secretsmanager:GetSecretValue"]
        Resource = [aws_secretsmanager_secret.db_migrator.arn]
      },
      {
        Sid      = "WriteEncryptedBackups"
        Effect   = "Allow"
        Action   = ["s3:PutObject", "s3:GetObject", "s3:ListBucket"]
        Resource = [aws_s3_bucket.backups.arn, "${aws_s3_bucket.backups.arn}/*"]
      },
      {
        Sid      = "UseBackupCMK"
        Effect   = "Allow"
        Action   = ["kms:Encrypt", "kms:Decrypt", "kms:GenerateDataKey"]
        Resource = [aws_kms_key.prod.arn]
      }
    ]
  })
}
