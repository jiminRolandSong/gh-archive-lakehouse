output "raw_bucket" {
  value = aws_s3_bucket.raw.bucket
}

output "lake_bucket" {
  value = aws_s3_bucket.lake.bucket
}

output "glue_databases" {
  value = [for db in aws_glue_catalog_database.layer : db.name]
}

output "bench_glue_databases" {
  value = [for db in aws_glue_catalog_database.bench : db.name]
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

output "ci_role_name" {
  description = "GitHub Actions가 빌리는 역할 (ARN은 계정 ID가 들어가서 워크플로에서 만든다)"
  value       = aws_iam_role.ci.name
}

output "ingest_function_name" {
  description = "매시 수집 Lambda. 손으로 실행: aws lambda invoke --function-name <이름> ..."
  value       = aws_lambda_function.ingest.function_name
}

# 매일 작업(MWAA Serverless) 워크플로를 만들 때 넘기는 값 (orchestration/mwaa/README.md)
output "mwaa_bucket" {
  value = aws_s3_bucket.mwaa.bucket
}

output "mwaa_role_arn" {
  value = aws_iam_role.mwaa.arn
}

output "pipeline_subnet_ids" {
  value = aws_subnet.pipeline_private[*].id
}

output "pipeline_security_group_id" {
  value = aws_security_group.pipeline_workers.id
}

output "daily_workflow_arn" {
  description = "매일 작업 워크플로. 손으로 실행: aws mwaa-serverless start-workflow-run --workflow-arn <ARN>"
  value       = aws_cloudformation_stack.daily_workflow.outputs["WorkflowArn"]
}

output "streamlit_user_name" {
  description = "Streamlit 읽기 전용 사용자. 키: aws iam create-access-key --user-name <이름>"
  value       = aws_iam_user.streamlit.name
}

output "grafana_role_arn" {
  description = "Grafana 데이터 소스 두 개의 Assume Role ARN 칸에 넣는 값"
  value       = aws_iam_role.grafana.arn
}
