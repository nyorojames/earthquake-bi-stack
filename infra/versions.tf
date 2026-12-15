terraform {
  required_version = ">= 1.10"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 6.40"
    }
  }
}

provider "aws" {
  region  = var.region
  profile = var.aws_profile
}

# Who is running Terraform. Gives the account ID without writing it in the repo.
data "aws_caller_identity" "current" {}
