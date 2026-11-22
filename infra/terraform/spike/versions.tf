terraform {
  required_version = ">= 1.6"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 6.0"
    }
  }

  # 스파이크용이라 상태 파일은 로컬에 둔다 (ADR-018).
  # destroy 전까지 terraform.tfstate를 지우면 안 된다.
}

provider "aws" {
  region = var.region

  default_tags {
    tags = {
      Project   = "gh-archive-lakehouse"
      Stage     = "spike"
      ManagedBy = "terraform"
    }
  }
}
