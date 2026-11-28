output "raw_bucket" {
  value = aws_s3_bucket.raw.bucket
}

output "lake_bucket" {
  value = aws_s3_bucket.lake.bucket
}

output "glue_databases" {
  value = [for db in aws_glue_catalog_database.layer : db.name]
}

output "athena_workgroup" {
  value = aws_athena_workgroup.main.name
}

output "bench_instance_id" {
  value = var.create_bench_ec2 ? aws_instance.bench[0].id : null
}

output "bench_connect_command" {
  description = "EC2 접속 명령 (AWS CLI와 Session Manager 플러그인 필요)"
  value       = var.create_bench_ec2 ? "aws ssm start-session --region ${var.region} --target ${aws_instance.bench[0].id}" : null
}
