# 계정 전체 월 비용 알림 (CLAUDE.md §6). 실제 80% 도달, 예상 100% 초과 때 메일을 보낸다.
# 알림만 보내고 리소스를 멈추지는 않는다.
resource "aws_budgets_budget" "monthly" {
  name         = "gh-archive-monthly"
  budget_type  = "COST"
  limit_amount = var.monthly_budget_usd
  limit_unit   = "USD"
  time_unit    = "MONTHLY"

  notification {
    comparison_operator        = "GREATER_THAN"
    threshold                  = 80
    threshold_type             = "PERCENTAGE"
    notification_type          = "ACTUAL"
    subscriber_email_addresses = [var.budget_email]
  }

  notification {
    comparison_operator        = "GREATER_THAN"
    threshold                  = 100
    threshold_type             = "PERCENTAGE"
    notification_type          = "FORECASTED"
    subscriber_email_addresses = [var.budget_email]
  }
}
