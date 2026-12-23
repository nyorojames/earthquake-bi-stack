# Infrastructure as code (Terraform)

The AWS resources of this project were first created by hand in the console.
This folder describes them as code, so they can be reviewed, versioned and
rebuilt instead of clicked together again.

| File | What it describes |
|---|---|
| `versions.tf` | Terraform and AWS provider versions, region, credentials profile |
| `variables.tf` | Names (bucket, workgroup, database, user) and the alert email |
| `s3.tf` | The private bucket: public access blocked, ACLs off, SSE-S3 encryption, delete protection |
| `athena.tf` | Glue database `quakes` and Athena workgroup `earthquakes-wg` (1 GB per-query limit) |
| `iam.tf` | The pipeline user `quakes-dev` and the exact list of policies attached to it |
| `budget.tf` | The zero-spend budget alert |
| `imports.tf` | Adopts the resources that already exist instead of creating new ones |

Tables and views are not here: they are created by the SQL files in `sql/`.
Terraform manages the infrastructure, the SQL files manage the schema.

## One-time setup

1. Install Terraform 1.10 or newer:
   ```bash
   winget install Hashicorp.Terraform
   ```
2. Terraform needs a profile with IAM and Budgets rights, which `quakes-dev`
   deliberately does not have. In the IAM console create a user
   `terraform-admin`, attach `AdministratorAccess`, create an access key for
   the CLI, then:
   ```bash
   aws configure --profile terraform-admin
   ```
   Deactivate this key whenever you are not using Terraform.
3. `terraform plan` and `terraform apply` ask for `budget_alert_email`: type
   the address the budget alert already goes to. It is never stored in the
   repository.

## Plan (read-only)

```bash
terraform init
```
```bash
terraform plan
```

`plan` only reads from AWS and changes nothing. The expected result is:

```
Plan: 9 to import, 0 to add, 0 to change, 0 to destroy.
```

Any `~` (change) line means the code and the console differ. The fix is to
change the code to match AWS, not the other way round, until the plan shows
0 to change.

## Apply

```bash
terraform apply
```

With 0 to add, change and destroy, `apply` only records the resources in
`terraform.tfstate` (Terraform's memory of what it manages). Nothing in AWS
changes. The state file stays on this computer and is not committed.
