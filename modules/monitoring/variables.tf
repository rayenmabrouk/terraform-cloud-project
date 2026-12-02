variable "name_prefix" {
  description = "Prefix for resource names: <project>-<environment>."
  type        = string
}

variable "alb_arn_suffix" {
  description = "ALB identifier for CloudWatch metrics (aws_lb.arn_suffix)."
  type        = string
}

variable "target_group_arn_suffix" {
  description = "Target group identifier for CloudWatch metrics."
  type        = string
}

variable "asg_name" {
  description = "Auto Scaling Group to monitor."
  type        = string
}

variable "db_identifier" {
  description = "RDS instance identifier to monitor."
  type        = string
}

variable "alert_email" {
  description = "E-mail address that receives the alarms (empty = no subscription)."
  type        = string
  default     = ""
}

variable "cpu_alarm_threshold" {
  description = "Average CPU (%) of the web tier that raises an alarm."
  type        = number
  default     = 80
}

variable "tags" {
  description = "Extra tags merged into every resource."
  type        = map(string)
  default     = {}
}
