# =============================================================================
# Sentinel AI — Isolated Production VPC, Subnets, Flow Logs & Security Groups
# =============================================================================

resource "aws_vpc" "prod" {
  cidr_block           = var.vpc_cidr
  enable_dns_hostnames = true
  enable_dns_support   = true

  tags = {
    Name = "sentinel-prod-vpc"
  }
}

resource "aws_internet_gateway" "prod" {
  vpc_id = aws_vpc.prod.id
  tags   = { Name = "sentinel-prod-igw" }
}

# --- Subnet Tiers across 2 AZs ---
resource "aws_subnet" "public" {
  count                   = 2
  vpc_id                  = aws_vpc.prod.id
  cidr_block              = cidrsubnet(var.vpc_cidr, 8, count.index) # 10.20.0.0/24, 10.20.1.0/24
  availability_zone       = var.availability_zones[count.index]
  map_public_ip_on_launch = false

  tags = {
    Name = "sentinel-prod-public-${count.index + 1}"
    Tier = "public-edge"
  }
}

resource "aws_subnet" "private_app" {
  count             = 2
  vpc_id            = aws_vpc.prod.id
  cidr_block        = cidrsubnet(var.vpc_cidr, 8, 10 + count.index) # 10.20.10.0/24, 10.20.11.0/24
  availability_zone = var.availability_zones[count.index]

  tags = {
    Name = "sentinel-prod-app-${count.index + 1}"
    Tier = "private-app"
  }
}

resource "aws_subnet" "private_data" {
  count             = 2
  vpc_id            = aws_vpc.prod.id
  cidr_block        = cidrsubnet(var.vpc_cidr, 8, 20 + count.index) # 10.20.20.0/24, 10.20.21.0/24
  availability_zone = var.availability_zones[count.index]

  tags = {
    Name = "sentinel-prod-data-${count.index + 1}"
    Tier = "private-data"
  }
}

resource "aws_subnet" "private_mgmt" {
  count             = 2
  vpc_id            = aws_vpc.prod.id
  cidr_block        = cidrsubnet(var.vpc_cidr, 8, 30 + count.index) # 10.20.30.0/24, 10.20.31.0/24
  availability_zone = var.availability_zones[count.index]

  tags = {
    Name = "sentinel-prod-mgmt-${count.index + 1}"
    Tier = "private-mgmt"
  }
}

# --- NAT Gateway (1 in lean tier, 2 in ha tier) ---
locals {
  nat_count = var.sizing_tier == "ha" ? 2 : 1
}

resource "aws_eip" "nat" {
  count  = local.nat_count
  domain = "vpc"
  tags   = { Name = "sentinel-prod-nat-eip-${count.index + 1}" }
}

resource "aws_nat_gateway" "prod" {
  count         = local.nat_count
  allocation_id = aws_eip.nat[count.index].id
  subnet_id     = aws_subnet.public[count.index].id
  tags          = { Name = "sentinel-prod-nat-${count.index + 1}" }
  depends_on    = [aws_internet_gateway.prod]
}

# --- Route Tables ---
resource "aws_route_table" "public" {
  vpc_id = aws_vpc.prod.id
  route {
    cidr_block = "0.0.0.0/0"
    gateway_id = aws_internet_gateway.prod.id
  }
  tags = { Name = "sentinel-prod-rt-public" }
}

resource "aws_route_table_association" "public" {
  count          = 2
  subnet_id      = aws_subnet.public[count.index].id
  route_table_id = aws_route_table.public.id
}

resource "aws_route_table" "private_app" {
  count  = local.nat_count
  vpc_id = aws_vpc.prod.id
  route {
    cidr_block     = "0.0.0.0/0"
    nat_gateway_id = aws_nat_gateway.prod[count.index].id
  }
  tags = { Name = "sentinel-prod-rt-app-${count.index + 1}" }
}

resource "aws_route_table_association" "private_app" {
  count          = 2
  subnet_id      = aws_subnet.private_app[count.index].id
  route_table_id = aws_route_table.private_app[local.nat_count == 1 ? 0 : count.index].id
}

# Private Data Route Table: NO IGW, NO NAT (100% air-gapped from internet)
resource "aws_route_table" "private_data" {
  vpc_id = aws_vpc.prod.id
  tags   = { Name = "sentinel-prod-rt-data-isolated" }
}

resource "aws_route_table_association" "private_data" {
  count          = 2
  subnet_id      = aws_subnet.private_data[count.index].id
  route_table_id = aws_route_table.private_data.id
}

resource "aws_route_table_association" "private_mgmt" {
  count          = 2
  subnet_id      = aws_subnet.private_mgmt[count.index].id
  route_table_id = aws_route_table.private_app[0].id
}

# --- VPC Flow Logs (Audit Trail) ---
resource "aws_cloudwatch_log_group" "vpc_flow" {
  name              = "/sentinel/prod/vpc-flow-logs"
  retention_in_days = var.log_retention_days
  kms_key_id        = aws_kms_key.prod.arn
}

resource "aws_iam_role" "vpc_flow" {
  name = "sentinel-prod-vpc-flow-role"
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Principal = { Service = "vpc-flow-logs.amazonaws.com" }
      Action    = "sts:AssumeRole"
    }]
  })
}

resource "aws_iam_role_policy" "vpc_flow" {
  name = "sentinel-prod-vpc-flow-policy"
  role = aws_iam_role.vpc_flow.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect   = "Allow"
      Action   = ["logs:CreateLogStream", "logs:PutLogEvents", "logs:DescribeLogGroups", "logs:DescribeLogStreams"]
      Resource = "${aws_cloudwatch_log_group.vpc_flow.arn}:*"
    }]
  })
}

resource "aws_flow_log" "prod" {
  iam_role_arn    = aws_iam_role.vpc_flow.arn
  log_destination = aws_cloudwatch_log_group.vpc_flow.arn
  traffic_type    = "ALL"
  vpc_id          = aws_vpc.prod.id
}

# =============================================================================
# Security Groups (Zero-Trust Tier Segmentation)
# =============================================================================

# 1. Edge ALB SG (remains locked to admin_vpn_cidrs until expose_public_ingress = true)
resource "aws_security_group" "alb" {
  name        = "sentinel-prod-alb-sg"
  description = "Edge HTTPS/HTTP ingress for Sentinel AI production ALB"
  vpc_id      = aws_vpc.prod.id

  ingress {
    description = "TLS HTTPS ingress (restricted unless expose_public_ingress is explicitly enabled)"
    from_port   = 443
    to_port     = 443
    protocol    = "tcp"
    cidr_blocks = var.expose_public_ingress ? ["0.0.0.0/0"] : (length(var.admin_vpn_cidrs) > 0 ? var.admin_vpn_cidrs : ["127.0.0.1/32"])
  }

  ingress {
    description = "HTTP redirect to HTTPS"
    from_port   = 80
    to_port     = 80
    protocol    = "tcp"
    cidr_blocks = var.expose_public_ingress ? ["0.0.0.0/0"] : (length(var.admin_vpn_cidrs) > 0 ? var.admin_vpn_cidrs : ["127.0.0.1/32"])
  }

  egress {
    description = "Forward only to private app tier"
    from_port   = 0
    to_port     = 0
    protocol    = "-1"
    cidr_blocks = [for s in aws_subnet.private_app : s.cidr_block]
  }

  tags = { Name = "sentinel-prod-alb-sg" }
}

# 2. App & Worker Tier SG
resource "aws_security_group" "app" {
  name        = "sentinel-prod-app-sg"
  description = "API, Frontend, and Celery Worker compute nodes"
  vpc_id      = aws_vpc.prod.id

  ingress {
    description     = "HTTPS/HTTP from Edge ALB to Reverse Proxy"
    from_port       = 443
    to_port         = 443
    protocol        = "tcp"
    security_groups = [aws_security_group.alb.id]
  }

  ingress {
    description     = "Frontend & API target ports from Edge ALB"
    from_port       = 3000
    to_port         = 3000
    protocol        = "tcp"
    security_groups = [aws_security_group.alb.id]
  }

  ingress {
    description     = "FastAPI port from Edge ALB"
    from_port       = 8000
    to_port         = 8000
    protocol        = "tcp"
    security_groups = [aws_security_group.alb.id]
  }

  egress {
    description = "HTTPS egress for LLM APIs, GitHub API, and AWS Secrets/ECR/S3"
    from_port   = 443
    to_port     = 443
    protocol    = "tcp"
    cidr_blocks = ["0.0.0.0/0"]
  }

  egress {
    description = "PostgreSQL internal access"
    from_port   = 5432
    to_port     = 5432
    protocol    = "tcp"
    cidr_blocks = [for s in aws_subnet.private_data : s.cidr_block]
  }

  egress {
    description = "Redis TLS internal access"
    from_port   = 6379
    to_port     = 6379
    protocol    = "tcp"
    cidr_blocks = [for s in aws_subnet.private_data : s.cidr_block]
  }

  egress {
    description = "EFS NFSv4 internal access"
    from_port   = 2049
    to_port     = 2049
    protocol    = "tcp"
    cidr_blocks = [for s in aws_subnet.private_data : s.cidr_block]
  }

  egress {
    description = "Sandbox Proxy mTLS access"
    from_port   = 2376
    to_port     = 2376
    protocol    = "tcp"
    cidr_blocks = [for s in aws_subnet.private_app : s.cidr_block]
  }

  tags = { Name = "sentinel-prod-app-sg" }
}

# 3. Dedicated Isolated Sandbox Host SG (accepts ONLY mTLS :2376 from App/Worker SG)
resource "aws_security_group" "sandbox" {
  name        = "sentinel-prod-sandbox-sg"
  description = "Dedicated gVisor sandbox host running mTLS sandbox-proxy"
  vpc_id      = aws_vpc.prod.id

  ingress {
    description     = "mTLS Docker Socket Proxy from API/Worker SG only"
    from_port       = 2376
    to_port         = 2376
    protocol        = "tcp"
    security_groups = [aws_security_group.app.id]
  }

  egress {
    description = "EFS shared scratch mount only"
    from_port   = 2049
    to_port     = 2049
    protocol    = "tcp"
    cidr_blocks = [for s in aws_subnet.private_data : s.cidr_block]
  }

  egress {
    description = "HTTPS ECR image pull / SSM agent only (ephemeral sandboxes run --network=none)"
    from_port   = 443
    to_port     = 443
    protocol    = "tcp"
    cidr_blocks = ["0.0.0.0/0"]
  }

  tags = { Name = "sentinel-prod-sandbox-sg" }
}

# 4. Data Tier SG (PostgreSQL, Redis, EFS) — ZERO egress rules
resource "aws_security_group" "data" {
  name        = "sentinel-prod-data-sg"
  description = "Managed PostgreSQL, Redis, and EFS storage"
  vpc_id      = aws_vpc.prod.id

  ingress {
    description     = "PostgreSQL from App/Worker/Migrate"
    from_port       = 5432
    to_port         = 5432
    protocol        = "tcp"
    security_groups = [aws_security_group.app.id, aws_security_group.mgmt.id]
  }

  ingress {
    description     = "Redis TLS from App/Worker"
    from_port       = 6379
    to_port         = 6379
    protocol        = "tcp"
    security_groups = [aws_security_group.app.id, aws_security_group.mgmt.id]
  }

  ingress {
    description     = "EFS NFSv4 from App/Worker and Sandbox host"
    from_port       = 2049
    to_port         = 2049
    protocol        = "tcp"
    security_groups = [aws_security_group.app.id, aws_security_group.sandbox.id, aws_security_group.mgmt.id]
  }

  tags = { Name = "sentinel-prod-data-sg" }
}

# 5. Private Management & Monitoring SG (Prometheus, Grafana, Backup Runner)
resource "aws_security_group" "mgmt" {
  name        = "sentinel-prod-mgmt-sg"
  description = "Private observability & backup runner subnet"
  vpc_id      = aws_vpc.prod.id

  dynamic "ingress" {
    for_each = length(var.admin_vpn_cidrs) > 0 ? [1] : []
    content {
      description = "Grafana/Prometheus UI via corporate VPN CIDR only"
      from_port   = 3001
      to_port     = 3001
      protocol    = "tcp"
      cidr_blocks = var.admin_vpn_cidrs
    }
  }

  egress {
    description = "Scrape exporters, query DB for backups, upload encrypted S3 backups"
    from_port   = 0
    to_port     = 0
    protocol    = "-1"
    cidr_blocks = ["0.0.0.0/0"]
  }

  tags = { Name = "sentinel-prod-mgmt-sg" }
}
