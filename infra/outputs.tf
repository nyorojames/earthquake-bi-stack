output "bucket" {
  value = aws_s3_bucket.data.bucket
}

output "athena_workgroup" {
  value = aws_athena_workgroup.main.name
}

output "athena_results_location" {
  value = aws_athena_workgroup.main.configuration[0].result_configuration[0].output_location
}
