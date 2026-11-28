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
