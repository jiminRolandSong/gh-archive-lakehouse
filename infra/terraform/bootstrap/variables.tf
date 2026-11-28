variable "region" {
  description = "AWS 리전. 운영 리소스(raw 버킷, Lambda)와 같은 us-east-1 (ADR-020)."
  type        = string
  default     = "us-east-1"
}
