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

output "mwaa_role_arn" {
  description = "create-workflow --role-arn 에 넣는 실행 역할"
  value       = var.create_mwaa ? aws_iam_role.mwaa[0].arn : null
}

output "mwaa_network_configuration" {
  description = "create-workflow --network-configuration 에 넣을 JSON"
  value = var.create_mwaa_vpc ? jsonencode({
    SubnetIds        = aws_subnet.mwaa_private[*].id
    SecurityGroupIds = [aws_security_group.mwaa[0].id]
  }) : null
}
