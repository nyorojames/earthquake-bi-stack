# Emails an alert as soon as actual spending passes $0.01 in a month.
resource "aws_budgets_budget" "zero_spend" {
  name         = "My Zero-Spend Budget"
  budget_type  = "COST"
  limit_amount = "1.0"
  limit_unit   = "USD"
  time_unit    = "MONTHLY"

  notification {
    notification_type          = "ACTUAL"
    comparison_operator        = "GREATER_THAN"
    threshold                  = 0.01
    threshold_type             = "ABSOLUTE_VALUE"
    subscriber_email_addresses = [var.budget_alert_email]
  }
}
