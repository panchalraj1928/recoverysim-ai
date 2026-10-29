provider "aws" {
  region = var.aws_region

  default_tags {
    tags = {
      Project     = "RecoverySim-AI"
      Environment = var.environment
      ManagedBy   = "Terraform"
    }
  }
}
