variable "aws_region" {
  description = "The AWS region to deploy RecoverySim AI resources into."
  type        = string
  default     = "us-east-1"
}

variable "environment" {
  description = "Deployment environment name (dev, staging, production)."
  type        = string
  default     = "dev"
}

variable "app_name" {
  description = "Application identifier prefix."
  type        = string
  default     = "recoverysim-ai"
}

variable "enable_ecs_service" {
  description = "Safe-by-default flag to gate actual container deployment until explicitly authorized."
  type        = bool
  default     = false
}
