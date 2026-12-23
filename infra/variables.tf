variable "region" {
  description = "AWS region of every resource in the project."
  type        = string
  default     = "eu-north-1"
}

variable "aws_profile" {
  description = "Profile from `aws configure` that runs Terraform. It needs IAM and Budgets rights, which quakes-dev does not have."
  type        = string
  default     = "terraform-admin"
}

variable "bucket_name" {
  description = "The project's private S3 bucket (raw/, curated/, athena-results/)."
  type        = string
  default     = "earthquakes-bi-james"
}

variable "workgroup_name" {
  description = "Athena workgroup used by the SQL files and Power BI."
  type        = string
  default     = "earthquakes-wg"
}

variable "database_name" {
  description = "Glue/Athena database that holds the tables and views."
  type        = string
  default     = "quakes"
}

variable "pipeline_user" {
  description = "IAM user that runs the ETL scripts and the Power BI connection."
  type        = string
  default     = "quakes-dev"
}

variable "budget_alert_email" {
  description = "Where the budget alert is sent. Terraform asks for it, so it is never stored in the repository."
  type        = string
}
