# The Glue database is the catalog that Athena reads table definitions from.
# The tables and views themselves are created by the SQL files in sql/:
# Terraform manages the infrastructure, the SQL files manage the schema.
resource "aws_glue_catalog_database" "quakes" {
  name = var.database_name
}

resource "aws_athena_workgroup" "main" {
  name = var.workgroup_name

  configuration {
    # Cost guardrail: any query that would scan more than 1 GB is cancelled.
    bytes_scanned_cutoff_per_query = 1073741824

    # false: the console's own result location still wins over the one below.
    enforce_workgroup_configuration    = false
    publish_cloudwatch_metrics_enabled = true

    result_configuration {
      output_location = "s3://${aws_s3_bucket.data.bucket}/athena-results/"
    }
  }
}
