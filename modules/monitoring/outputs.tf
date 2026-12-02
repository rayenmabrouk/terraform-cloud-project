output "dashboard_url" {
  description = "CloudWatch dashboard of the environment."
  value       = "https://${data.aws_region.current.name}.console.aws.amazon.com/cloudwatch/home?region=${data.aws_region.current.name}#dashboards:name=${aws_cloudwatch_dashboard.this.dashboard_name}"
}

output "alerts_topic_arn" {
  description = "SNS topic that receives the alarms."
  value       = aws_sns_topic.alerts.arn
}
