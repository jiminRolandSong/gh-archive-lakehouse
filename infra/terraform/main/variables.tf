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

variable "github_oidc_repo" {
  description = <<-EOT
    CI 역할을 빌릴 수 있는 저장소. GitHub OIDC 토큰 sub의 앞부분 형식 그대로 쓴다:
    <owner>@<owner ID>/<repo>@<repo ID>. ID가 붙어 있어서, 같은 이름으로 저장소를 다시 만들어도
    역할을 빌릴 수 없다. ID는 비밀값이 아니다 (2026-11-28 CloudTrail에서 확인).
  EOT
  type        = string
  default     = "jiminRolandSong@124591008/gh-archive-lakehouse@1467174701"
}

# 매일 인사이트 모델 (ADR-025). 바꾸면 apply만 하면 된다 (워크플로 환경 변수).
variable "claude_model" {
  description = "Anthropic model ID for the daily insight"
  type        = string
  default     = "claude-sonnet-5-5"
}

# Grafana Cloud 연결 (ADR-036). 둘 다 비밀값이 아니다. Grafana의 CloudWatch 데이터 소스 설정 화면에 나온다.
variable "grafana_aws_account_id" {
  description = "Grafana Labs의 AWS 계정. 이 계정이 gh-archive-grafana 역할을 빌린다."
  type        = string
  default     = "008923505280"
}

variable "grafana_external_id" {
  description = "이 프로젝트의 Grafana Cloud 스택에만 붙는 외부 ID."
  type        = string
  default     = "1978893"
}
