variable "region" {
  description = "AWS 리전. raw 버킷과 같은 리전이어야 S3 → EC2 전송 요금이 없다 (ADR-017)."
  type        = string
  default     = "us-east-1"
}

variable "raw_bucket_name" {
  description = "기존 raw 버킷 이름 (v1 Lambda가 쓰는 버킷). 읽기만 하고 관리하지 않는다."
  type        = string
}

variable "create_ec2" {
  description = "측정용 EC2를 만들지 여부. EC2 스파이크(#10, #11)를 할 때만 true로 apply한다."
  type        = bool
  default     = false
}

variable "instance_type" {
  description = "측정용 EC2 종류 (ADR-017)."
  type        = string
  default     = "m7i.xlarge"
}

variable "auto_shutdown_minutes" {
  description = "부팅 후 자동 종료(중지)까지 분. 켜 둔 채 잊는 사고를 막는다."
  type        = number
  default     = 180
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
  description = "Budgets 알림 받을 이메일. 비워 두면 Budgets를 만들지 않는다."
  type        = string
  default     = ""
}

variable "create_mwaa" {
  description = "MWAA Serverless 스파이크(#1~3)용 실행 역할과 버킷 버전 관리를 만들지 여부."
  type        = bool
  default     = false
}

variable "create_mwaa_vpc" {
  description = "MWAA Serverless 워커용 사설 VPC와 VPC 엔드포인트(Athena·Glue 등)를 만들지 여부. 켜 둔 시간만큼 과금된다."
  type        = bool
  default     = false
}
