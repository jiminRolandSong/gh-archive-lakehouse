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
