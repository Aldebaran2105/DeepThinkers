variable "aws_region" {
  type = string
  default = "us-east-1"
}
variable "vpc_id" { type = string }
variable "subnet_id" { type = string }
variable "api_ingress_cidrs" {
  type = list(string)
  description = "Trusted ingress ranges; never 0.0.0.0/0. Empty disables ingress."
  default = []
  validation {
    condition = alltrue([for cidr in var.api_ingress_cidrs : cidr != "0.0.0.0/0" && cidr != "::/0"])
    error_message = "Public-anywhere API ingress is prohibited."
  }
}
variable "sagemaker_endpoint_arn" {
  type = string
  default = ""
}
variable "ssh_ingress_cidrs" {
  type = list(string)
  default = []
  validation {
    condition = alltrue([for cidr in var.ssh_ingress_cidrs : cidr != "0.0.0.0/0" && cidr != "::/0"])
    error_message = "Unrestricted SSH ingress is prohibited."
  }
}
variable "ssh_key_name" {
  type = string
  default = null
}
variable "api_domain" { type = string }
variable "project_tag" {
  type = string
  default = "OportunIA"
}
