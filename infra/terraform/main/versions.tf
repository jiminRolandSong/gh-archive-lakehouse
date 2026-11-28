terraform {
  required_version = ">= 1.10"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 6.0"
    }
  }

  # state는 bootstrap/이 만든 버킷에 둔다 (ADR-020).
  # 버킷 이름에 계정 ID가 들어가서 여기 쓰지 않고, init 때 backend.hcl로 넘긴다.
  backend "s3" {
    key          = "main/terraform.tfstate"
    region       = "us-east-1"
    encrypt      = true
    use_lockfile = true
  }
}

provider "aws" {
  region = var.region

  default_tags {
    tags = {
      Project   = "gh-archive-lakehouse"
      Stage     = "main"
      ManagedBy = "terraform"
    }
  }
}
