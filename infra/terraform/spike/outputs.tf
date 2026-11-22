output "spike_bucket" {
  value = aws_s3_bucket.spike.bucket
}

output "glue_database" {
  value = aws_glue_catalog_database.spike.name
}

output "athena_workgroup" {
  value = aws_athena_workgroup.spike.name
}

output "bench_instance_id" {
  value = var.create_ec2 ? aws_instance.bench[0].id : null
}

output "bench_connect_command" {
  description = "EC2 접속 명령 (AWS CLI와 Session Manager 플러그인 필요)"
  value       = var.create_ec2 ? "aws ssm start-session --region ${var.region} --target ${aws_instance.bench[0].id}" : null
}
