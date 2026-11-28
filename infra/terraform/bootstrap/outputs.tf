output "state_bucket_name" {
  description = "main/의 backend.hcl에 넣을 state 버킷 이름 (계정 ID 포함이라 커밋하지 않는다)."
  value       = aws_s3_bucket.tfstate.bucket
}
