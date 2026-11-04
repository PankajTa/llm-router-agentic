variable "aws_region" {
  description = "AWS region used for the ECS deployment."
  type        = string
}

variable "project_name" {
  description = "Name prefix for ECS and networking resources."
  type        = string
  default     = "llm-router-agentic"
}

variable "image_uri" {
  description = "Immutable container image URI in ECR."
  type        = string
}

variable "allowed_ingress_cidrs" {
  description = "Approved IPv4 CIDRs allowed to reach the API. Set deliberately."
  type        = list(string)
}

variable "database_url_secret_arn" {
  description = "Required Secrets Manager ARN containing the async PostgreSQL URL."
  type        = string
}

variable "provider_api_key_secret_arns" {
  description = "Map of environment variable names to Secrets Manager ARNs, such as OPENAI_API_KEY."
  type        = map(string)
  default     = {}
}

variable "task_environment_variables" {
  description = "Additional non-secret container environment variables."
  type        = map(string)
  default     = {}
}

variable "task_policy_arns" {
  description = "Optional least-privilege IAM policies attached to the ECS task role (for example, Bedrock inference access)."
  type        = list(string)
  default     = []
}

variable "task_cpu" {
  description = "Fargate task CPU units."
  type        = number
  default     = 512
}

variable "task_memory" {
  description = "Fargate task memory in MiB."
  type        = number
  default     = 1024
}
