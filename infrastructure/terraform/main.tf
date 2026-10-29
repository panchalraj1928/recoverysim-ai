# Safe-by-default AWS ECS / ECR / Network resource definitions for RecoverySim AI
# NOTE: Provisioning is gated by explicit configuration; never applied automatically.

resource "aws_ecr_repository" "backend" {
  name                 = "${var.app_name}-${var.environment}-backend"
  image_tag_mutability = "IMMUTABLE"

  image_scanning_configuration {
    scan_on_push = true
  }
}

resource "aws_cloudwatch_log_group" "backend_logs" {
  name              = "/ecs/${var.app_name}-${var.environment}-backend"
  retention_in_days = 30
}

resource "aws_ecs_cluster" "main" {
  name = "${var.app_name}-${var.environment}-cluster"

  setting {
    name  = "containerInsights"
    value = "enabled"
  }
}
