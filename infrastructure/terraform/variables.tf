# =============================================================================
# Sentinel AI — Production Infrastructure Variables
# =============================================================================

variable "aws_region" {
  description = "Target AWS region for isolated production deployment."
  type        = string
  default     = "us-east-1"
}

variable "environment" {
  description = "Must remain 'production' and completely isolated from staging."
  type        = string
  default     = "production"

  validation {
    condition     = var.environment == "production"
    error_message = "This blueprint is strictly for the isolated 'production' environment."
  }
}

variable "sentinel_image_tag" {
  description = "Immutable release tag for pinned container images (never :latest)."
  type        = string
  default     = "0.1.0"

  validation {
    condition     = var.sentinel_image_tag != "latest"
    error_message = "Mutable :latest tags are forbidden in production."
  }
}

variable "sizing_tier" {
  description = "Production sizing profile: 'lean' (single-region baseline) or 'ha' (Multi-AZ SLA)."
  type        = string
  default     = "lean"

  validation {
    condition     = contains(["lean", "ha"], var.sizing_tier)
    error_message = "sizing_tier must be 'lean' or 'ha'."
  }
}

# --- Networking & Firewall ---
variable "vpc_cidr" {
  description = "Production VPC CIDR (must not overlap with staging 10.10.0.0/16)."
  type        = string
  default     = "10.20.0.0/16"
}

variable "availability_zones" {
  description = "Two AZs in target region for subnet segmentation and HA."
  type        = list(string)
  default     = ["us-east-1a", "us-east-1b"]
}

variable "admin_vpn_cidrs" {
  description = "Trusted corporate/VPN CIDRs allowed to reach private management endpoints."
  type        = list(string)
  default     = []
}

# --- Domain & Public Exposure Gates (KEEP FALSE UNTIL EXPLICIT APPROVAL) ---
variable "prod_root_domain" {
  description = "Production base domain (e.g. sentinel.example.com), separate from staging."
  type        = string
  default     = "sentinel.example.com"
}

variable "enable_public_dns" {
  description = "Safety gate: keep false during preparation so zero public DNS records are created."
  type        = bool
  default     = false
}

variable "expose_public_ingress" {
  description = "Safety gate: keep false until approved; restricts ALB ingress when false."
  type        = bool
  default     = false
}

# --- Managed PostgreSQL 16 + pgvector ---
variable "db_name" {
  description = "Production PostgreSQL database name."
  type        = string
  default     = "sentinel_ai_prod"
}

variable "db_instance_class" {
  description = "RDS instance class (lean: db.m6i.large; ha: db.m6i.xlarge)."
  type        = string
  default     = "db.m6i.large"
}

variable "db_allocated_storage_gb" {
  description = "Initial gp3 storage (GiB) for PostgreSQL."
  type        = number
  default     = 100
}

variable "db_max_allocated_storage_gb" {
  description = "Storage autoscaling ceiling (GiB)."
  type        = number
  default     = 500
}

variable "db_backup_retention_days" {
  description = "Automated RDS snapshot & PITR WAL retention days."
  type        = number
  default     = 30
}

# --- Managed Redis 7 (TLS) ---
variable "redis_node_type" {
  description = "ElastiCache node type (lean: cache.t4g.medium; ha: cache.r6g.large)."
  type        = string
  default     = "cache.t4g.medium"
}

variable "redis_snapshot_retention_days" {
  description = "Automated Redis snapshot retention days."
  type        = number
  default     = 7
}

# --- Compute Sizing ---
variable "app_instance_type" {
  description = "EC2 instance type for App/Worker host(s) (lean: c6i.2xlarge; ha: c6i.xlarge x2)."
  type        = string
  default     = "c6i.2xlarge"
}

variable "sandbox_instance_type" {
  description = "EC2 instance type for dedicated gVisor sandbox host."
  type        = string
  default     = "m6i.large"
}

variable "ami_id" {
  description = "Hardened Ubuntu 24.04 LTS / Bottlerocket AMI ID for the target region."
  type        = string
  default     = "ami-replace-with-region-hardened-ubuntu-2404"
}

# --- Retention & Monitoring ---
variable "log_retention_days" {
  description = "CloudWatch / audit log retention days."
  type        = number
  default     = 90
}

variable "backup_noncurrent_retention_days" {
  description = "S3 backup retention before Glacier/expiration."
  type        = number
  default     = 90
}
