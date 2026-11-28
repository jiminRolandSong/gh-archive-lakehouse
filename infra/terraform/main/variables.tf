variable "region" {
  description = "AWS 리전. raw 버킷·Lambda·측정용 EC2와 같은 us-east-1 (ADR-020)."
  type        = string
  default     = "us-east-1"
}

variable "raw_bucket_name" {
  description = "기존 raw 버킷 이름 (v1 Lambda가 쓰는 버킷). 이 이름으로 import한다."
  type        = string
}

variable "athena_scan_limit_bytes" {
  description = "Athena 쿼리 하나가 스캔할 수 있는 최대 바이트. 넘으면 쿼리가 취소된다. 기본 10GB (약 0.05달러)."
  type        = number
  default     = 10737418240
}

variable "monthly_budget_usd" {
  description = "AWS Budgets 월 한도 (달러)."
  type        = string
  default     = "20"
}

variable "budget_email" {
  description = "Budgets 알림을 받을 이메일."
  type        = string
}

variable "create_bench_ec2" {
  description = "측정용 EC2와 전용 네트워크를 만들지 여부 (ADR-017). 측정할 때만 true로 apply하고, 끝나면 false로 apply해 디스크까지 지운다."
  type        = bool
  default     = false
}

variable "bench_instance_type" {
  description = "측정용 EC2 종류 (ADR-017). 바꾸면 결과의 하드웨어 칸과 비용 기준도 바뀐다."
  type        = string
  default     = "m7i.xlarge"
}

variable "auto_shutdown_minutes" {
  description = "부팅 후 자동 중지까지 분. 켜 둔 채 잊는 사고를 막는다."
  type        = number
  default     = 180
}

variable "github_repository" {
  description = "CI 역할을 빌릴 수 있는 GitHub 저장소 (owner/name)."
  type        = string
  default     = "jiminRolandSong/gh-archive-lakehouse"
}
