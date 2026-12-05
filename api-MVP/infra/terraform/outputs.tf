output "instance_id" { value = aws_instance.api.id }
output "private_ip" { value = aws_instance.api.private_ip }
output "security_group_id" { value = aws_security_group.api.id }
output "ssm_command" {
  value = "aws ssm start-session --target ${aws_instance.api.id} --region ${var.aws_region}"
}
