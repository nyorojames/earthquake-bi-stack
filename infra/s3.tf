# The data lake bucket. Its folders (raw/, curated/, athena-results/) are not
# resources: in S3 a "folder" is only the start of an object's key.

resource "aws_s3_bucket" "data" {
  bucket = var.bucket_name

  # The bucket holds all the data. Terraform refuses any plan that would delete it.
  lifecycle {
    prevent_destroy = true
  }
}

# Nobody outside the account can read the bucket, whatever a policy or ACL says.
resource "aws_s3_bucket_public_access_block" "data" {
  bucket = aws_s3_bucket.data.id

  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

# ACLs are switched off: access is decided by IAM policies only.
resource "aws_s3_bucket_ownership_controls" "data" {
  bucket = aws_s3_bucket.data.id

  rule {
    object_ownership = "BucketOwnerEnforced"
  }
}

# Every object is encrypted at rest with S3-managed keys (SSE-S3).
resource "aws_s3_bucket_server_side_encryption_configuration" "data" {
  bucket = aws_s3_bucket.data.id

  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm = "AES256"
    }
    bucket_key_enabled       = true
    blocked_encryption_types = ["SSE-C"]
  }
}
