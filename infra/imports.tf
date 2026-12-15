# Everything below was created by hand in the AWS console before this
# Terraform code existed. An import block tells Terraform: "this resource
# already exists, adopt it instead of creating a new one". The first plan
# should say "9 to import, 0 to add, 0 to change, 0 to destroy".

locals {
  account_id = data.aws_caller_identity.current.account_id
}

import {
  to = aws_s3_bucket.data
  id = var.bucket_name
}

import {
  to = aws_s3_bucket_public_access_block.data
  id = var.bucket_name
}

import {
  to = aws_s3_bucket_ownership_controls.data
  id = var.bucket_name
}

import {
  to = aws_s3_bucket_server_side_encryption_configuration.data
  id = var.bucket_name
}

import {
  to = aws_glue_catalog_database.quakes
  id = "${local.account_id}:${var.database_name}"
}

import {
  to = aws_athena_workgroup.main
  id = var.workgroup_name
}

import {
  to = aws_iam_user.pipeline
  id = var.pipeline_user
}

import {
  to = aws_iam_user_policy_attachments_exclusive.pipeline
  id = var.pipeline_user
}

import {
  to = aws_budgets_budget.zero_spend
  id = "${local.account_id}:My Zero-Spend Budget"
}
