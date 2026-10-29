output "ecr_repository_url" {
  description = "ECR repository URL for backend container images"
  value       = aws_ecr_repository.backend.repository_url
}

output "ecs_cluster_name" {
  description = "Name of the provisioned ECS cluster"
  value       = aws_ecs_cluster.main.name
}

output "cloudwatch_log_group" {
  description = "CloudWatch log group name for application logs"
  value       = aws_cloudwatch_log_group.backend_logs.name
}
