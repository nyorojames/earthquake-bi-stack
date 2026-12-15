# The user that runs the ETL scripts and Power BI's Athena connection.
resource "aws_iam_user" "pipeline" {
  name = var.pipeline_user

  lifecycle {
    # The console tags the user with each access key's description, using the
    # key ID as the tag name. Those tags are left alone and not written here.
    ignore_changes = [tags]
  }
}

# The complete list of managed policies attached to the user. "Exclusive":
# Terraform detaches any policy that is attached but not in this list.
resource "aws_iam_user_policy_attachments_exclusive" "pipeline" {
  user_name = aws_iam_user.pipeline.name
  policy_arns = [
    "arn:aws:iam::aws:policy/AmazonAthenaFullAccess",
    "arn:aws:iam::aws:policy/AmazonS3FullAccess",
    "arn:aws:iam::aws:policy/AWSGlueConsoleFullAccess",
  ]
}
