# Sentinel AI — Terraform Production Infrastructure Blueprint

> **PREPARATION ARTIFACT ONLY — DO NOT APPLY WITHOUT EXPLICIT APPROVAL.**
>
> Per Task 12 restrictions:
> - Zero cloud services have been purchased.
> - Zero paid resources have been created.
> - `enable_public_dns` and `expose_public_ingress` default to `false`.
> - Zero staging credentials or `.tfvars` secrets are stored here.

## Resource Topology

| File | Provisioned Component | Security & Isolation Controls |
| :--- | :--- | :--- |
| `versions.tf` | Terraform `>= 1.9`, AWS provider, encrypted remote S3 state skeleton | KMS-encrypted state & DynamoDB locking |
| `network.tf` | Isolated `10.20.0.0/16` VPC, 4 subnet tiers, VPC Flow Logs, 5 Security Groups | Data tier route table has zero IGW/NAT; Sandbox SG accepts only mTLS `:2376` |
| `storage_backups.tf` | KMS CMK, encrypted EFS (`/app_storage`, `/sandbox_scratch`), S3 backup bucket | Public access blocked, TLS-only bucket policy, 30/90/365d lifecycle |
| `database.tf` | Managed RDS PostgreSQL 16 + `pgvector` parameter group | `rds.force_ssl = 1`, `scram-sha-256`, KMS encryption, 30d PITR, deletion protection |
| `redis.tf` | Managed ElastiCache Redis 7 (Cluster Mode Disabled) | `transit_encryption_enabled = true`, `noeviction`, KMS at rest, `AUTH` from Secrets Manager |
| `secrets_iam.tf` | 6 Secrets Manager shells + 3 separated IAM roles | `app_runtime` cannot read `db-migrator`; `sandbox_host` cannot read DB/Redis/LLM/GitHub secrets |
| `edge_ingress.tf` | ALB, ACM cert, TLS 1.3 policy, `/docs` 404 block | Gated by `enable_public_dns = false` & `expose_public_ingress = false` |
| `compute.tf` | App/Worker ASG + Dedicated Sandbox ASG (`gVisor runsc`) | IMDSv2 mandatory with `http_put_response_hop_limit = 1` |

## Approved Execution Order (Only After Human Sign-Off)

1. Bootstrap remote Terraform state bucket & lock table in the dedicated production AWS account.
2. Populate `sentinel/prod/redis` (`{"redis_password": "..."}`) in Secrets Manager before `terraform apply`.
3. Run `terraform init` and `terraform plan -var-file=terraform.tfvars` (with `enable_public_dns = false`).
4. Apply core VPC, KMS, RDS, Redis, EFS, Secrets, and Compute (`terraform apply`).
5. Run [prod-bootstrap.sql](../database/prod-bootstrap.sql) against RDS PostgreSQL to create `sentinel_migrator` and `sentinel_app` (`NOSUPERUSER NOBYPASSRLS`).
6. Populate remaining Secrets Manager entries (`sentinel/prod/app`, `db-app`, `db-migrator`, `integrations`, `sandbox-mtls-certs`).
7. Obtain final cutover approval, then flip `enable_public_dns = true` and `expose_public_ingress = true` and create DNS records.
