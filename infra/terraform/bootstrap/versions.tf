terraform {
  # use_lockfile(S3 네이티브 잠금)이 1.10부터라서, 이 state 버킷을 쓰는 main/도 같은 기준을 둔다.
  required_version = ">= 1.10"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 6.0"
    }
  }

  # 이 폴더는 state 버킷 자체를 만드는 곳이라 상태 파일을 로컬에 둔다 (ADR-020).
  # terraform.tfstate는 gitignore 대상이다. 지워도 버킷은 남지만, 다시 관리하려면 import가 필요하다.
}

provider "aws" {
  region = var.region

  default_tags {
    tags = {
      Project   = "gh-archive-lakehouse"
      Stage     = "bootstrap"
      ManagedBy = "terraform"
    }
  }
}
