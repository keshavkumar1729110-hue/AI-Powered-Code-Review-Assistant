# =============================================================================
# Sentinel AI — Terraform Provider & Backend Baseline (PREPARATION ONLY)
# =============================================================================
# Do NOT run `terraform apply` without explicit human approval and a remote
# encrypted state backend (S3 + DynamoDB lock table) configured separately from
# staging.
# =============================================================================

terraform {
  required_version = ">= 1.9.0"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 5.80"
    }
  }

  # Uncomment and populate during approved provisioning bootstrap:
  # backend "s3" {
  #   bucket         = "sentinel-prod-tfstate-<account-id>"
  #   key            = "sentinel-ai/production/terraform.tfstate"
  #   region         = "us-east-1"
  #   encrypt        = true
  #   kms_key_id     = "alias/sentinel-prod-tfstate"
  #   dynamodb_table = "sentinel-prod-tfstate-lock"
  # }
}

provider "aws" {
  region = var.aws_region

  default_tags {
    tags = {
      Project     = "sentinel-ai"
      Environment = var.environment
      ManagedBy   = "terraform"
      ReleaseTag  = var.sentinel_image_tag
      Compliance  = "strict-prod-staging-isolation"
    }
  }
}
