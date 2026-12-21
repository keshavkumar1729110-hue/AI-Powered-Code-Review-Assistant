# =============================================================================
# Sentinel AI — Edge Ingress, ALB, ACM TLS & Public DNS Gate
# =============================================================================
# Public DNS records are DISABLED by default (`var.enable_public_dns = false`)
# and ALB ingress is locked down (`var.expose_public_ingress = false`) until
# explicit human approval is granted.
# =============================================================================

resource "aws_lb" "prod" {
  name               = "sentinel-prod-alb"
  internal           = !var.expose_public_ingress
  load_balancer_type = "application"
  security_groups    = [aws_security_group.alb.id]
  subnets            = var.expose_public_ingress ? aws_subnet.public[*].id : aws_subnet.private_app[*].id

  drop_invalid_header_fields = true
  enable_deletion_protection = true

  tags = { Name = "sentinel-prod-alb" }
}

resource "aws_lb_target_group" "frontend" {
  name        = "sentinel-prod-fe-tg"
  port        = 3000
  protocol    = "HTTP"
  vpc_id      = aws_vpc.prod.id
  target_type = "instance"

  health_check {
    path                = "/"
    matcher             = "200"
    interval            = 15
    timeout             = 5
    healthy_threshold   = 2
    unhealthy_threshold = 3
  }
}

resource "aws_lb_target_group" "api" {
  name        = "sentinel-prod-api-tg"
  port        = 8000
  protocol    = "HTTP"
  vpc_id      = aws_vpc.prod.id
  target_type = "instance"

  health_check {
    path                = "/api/v1/health"
    matcher             = "200"
    interval            = 15
    timeout             = 5
    healthy_threshold   = 2
    unhealthy_threshold = 3
  }
}

# ACM Certificate & Public DNS Records — ONLY provisioned when enable_public_dns = true
resource "aws_acm_certificate" "prod" {
  count                     = var.enable_public_dns ? 1 : 0
  domain_name               = "app.${var.prod_root_domain}"
  subject_alternative_names = ["api.${var.prod_root_domain}"]
  validation_method         = "DNS"

  lifecycle {
    create_before_destroy = true
  }
}

resource "aws_lb_listener" "http_redirect" {
  load_balancer_arn = aws_lb.prod.arn
  port              = 80
  protocol          = "HTTP"

  default_action {
    type = "redirect"
    redirect {
      port        = "443"
      protocol    = "HTTPS"
      status_code = "HTTP_301"
    }
  }
}

resource "aws_lb_listener" "https" {
  count             = var.enable_public_dns ? 1 : 0
  load_balancer_arn = aws_lb.prod.arn
  port              = 443
  protocol          = "HTTPS"
  ssl_policy        = "ELBSecurityPolicy-TLS13-1-2-2021-06"
  certificate_arn   = aws_acm_certificate.prod[0].arn

  default_action {
    type             = "forward"
    target_group_arn = aws_lb_target_group.frontend.arn
  }
}

resource "aws_lb_listener_rule" "api_host" {
  count        = var.enable_public_dns ? 1 : 0
  listener_arn = aws_lb_listener.https[0].arn
  priority     = 10

  action {
    type             = "forward"
    target_group_arn = aws_lb_target_group.api.arn
  }

  condition {
    host_header {
      values = ["api.${var.prod_root_domain}"]
    }
  }
}

# Block public access to Swagger/OpenAPI endpoints at ALB edge
resource "aws_lb_listener_rule" "block_api_docs" {
  count        = var.enable_public_dns ? 1 : 0
  listener_arn = aws_lb_listener.https[0].arn
  priority     = 5

  action {
    type = "fixed-response"
    fixed_response {
      content_type = "application/json"
      message_body = "{\"data\":null,\"meta\":{},\"error\":{\"code\":\"not_found\",\"message\":\"Not Found\"}}"
      status_code  = "404"
    }
  }

  condition {
    host_header {
      values = ["api.${var.prod_root_domain}"]
    }
  }

  condition {
    path_pattern {
      values = ["/docs", "/docs/*", "/redoc", "/redoc/*", "/openapi.json"]
    }
  }
}
