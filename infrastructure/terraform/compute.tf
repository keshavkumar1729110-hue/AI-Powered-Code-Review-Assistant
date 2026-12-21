# =============================================================================
# Sentinel AI — Compute Nodes (App/Worker Host + Dedicated gVisor Sandbox Host)
# =============================================================================
# Enforces IMDSv2 (http_tokens = required, hop_limit = 1) so containers cannot
# read instance IAM credentials, and isolates untrusted pytest execution onto
# a dedicated host running gVisor (runsc) + mTLS sandbox-proxy.
# =============================================================================

resource "aws_launch_template" "app" {
  name_prefix   = "sentinel-prod-app-"
  image_id      = var.ami_id
  instance_type = var.app_instance_type

  iam_instance_profile {
    name = aws_iam_instance_profile.app_runtime.name
  }

  metadata_options {
    http_endpoint               = "enabled"
    http_tokens                 = "required" # IMDSv2 mandatory
    http_put_response_hop_limit = 1          # Prevents containers from reaching IMDS
  }

  block_device_mappings {
    device_name = "/dev/sda1"
    ebs {
      volume_size           = 100
      volume_type           = "gp3"
      encrypted             = true
      kms_key_id            = aws_kms_key.prod.arn
      delete_on_termination = true
    }
  }

  vpc_security_group_ids = [aws_security_group.app.id]

  tag_specifications {
    resource_type = "instance"
    tags          = { Name = "sentinel-prod-app-node" }
  }
}

resource "aws_autoscaling_group" "app" {
  name                = "sentinel-prod-app-asg"
  desired_capacity    = var.sizing_tier == "ha" ? 2 : 1
  min_size            = var.sizing_tier == "ha" ? 2 : 1
  max_size            = var.sizing_tier == "ha" ? 6 : 2
  vpc_zone_identifier = aws_subnet.private_app[*].id
  target_group_arns   = [aws_lb_target_group.frontend.arn, aws_lb_target_group.api.arn]

  launch_template {
    id      = aws_launch_template.app.id
    version = "$Latest"
  }

  health_check_type         = "EC2"
  health_check_grace_period = 120
}

# Dedicated Isolated Sandbox Host (runs gVisor runsc + mTLS sandbox-proxy)
resource "aws_launch_template" "sandbox" {
  name_prefix   = "sentinel-prod-sandbox-"
  image_id      = var.ami_id
  instance_type = var.sandbox_instance_type

  iam_instance_profile {
    name = aws_iam_instance_profile.sandbox_host.name
  }

  metadata_options {
    http_endpoint               = "enabled"
    http_tokens                 = "required"
    http_put_response_hop_limit = 1
  }

  block_device_mappings {
    device_name = "/dev/sda1"
    ebs {
      volume_size           = 50
      volume_type           = "gp3"
      encrypted             = true
      kms_key_id            = aws_kms_key.prod.arn
      delete_on_termination = true
    }
  }

  vpc_security_group_ids = [aws_security_group.sandbox.id]

  tag_specifications {
    resource_type = "instance"
    tags          = { Name = "sentinel-prod-sandbox-node" }
  }
}

resource "aws_autoscaling_group" "sandbox" {
  name                = "sentinel-prod-sandbox-asg"
  desired_capacity    = var.sizing_tier == "ha" ? 2 : 1
  min_size            = 1
  max_size            = 4
  vpc_zone_identifier = aws_subnet.private_app[*].id

  launch_template {
    id      = aws_launch_template.sandbox.id
    version = "$Latest"
  }
}
