data "aws_ami" "ubuntu" {
  most_recent = true
  owners = ["099720109477"]
  filter {
    name = "name"
    values = ["ubuntu/images/hvm-ssd/ubuntu-noble-24.04-amd64-server-*"]
  }
  filter {
    name = "architecture"
    values = ["x86_64"]
  }
  filter {
    name = "virtualization-type"
    values = ["hvm"]
  }
}
resource "aws_security_group" "api" {
  name_prefix = "oportunia-api-"
  description = "Trusted HTTPS ingress; administration through SSM"
  vpc_id = var.vpc_id
  dynamic "ingress" {
    for_each = var.api_ingress_cidrs
    content {
      from_port = 443
      to_port = 443
      protocol = "tcp"
      cidr_blocks = [ingress.value]
    }
  }
  dynamic "ingress" {
    for_each = var.api_ingress_cidrs
    content {
      from_port = 80
      to_port = 80
      protocol = "tcp"
      cidr_blocks = [ingress.value]
    }
  }
  dynamic "ingress" {
    for_each = var.ssh_ingress_cidrs
    content {
      from_port = 22
      to_port = 22
      protocol = "tcp"
      cidr_blocks = [ingress.value]
    }
  }
  egress {
    from_port = 0
    to_port = 0
    protocol = "-1"
    cidr_blocks = ["0.0.0.0/0"]
  }
  tags = { Name = "${var.project_tag}-api" }
}
resource "aws_iam_role" "ec2" {
  name = "${var.project_tag}-api-ec2"
  assume_role_policy = jsonencode({ Version = "2012-10-17", Statement = [{ Effect = "Allow", Principal = { Service = "ec2.amazonaws.com" }, Action = "sts:AssumeRole" }] })
}
resource "aws_iam_role_policy_attachment" "ssm" {
  role = aws_iam_role.ec2.name
  policy_arn = "arn:aws:iam::aws:policy/AmazonSSMManagedInstanceCore"
}
resource "aws_iam_role_policy" "sagemaker" {
  count = var.sagemaker_endpoint_arn == "" ? 0 : 1
  role = aws_iam_role.ec2.id
  policy = jsonencode({ Version = "2012-10-17", Statement = [{ Effect = "Allow", Action = ["sagemaker:InvokeEndpoint"], Resource = var.sagemaker_endpoint_arn }] })
}
resource "aws_iam_instance_profile" "ec2" {
  name = "${var.project_tag}-api"
  role = aws_iam_role.ec2.name
}
resource "aws_instance" "api" {
  ami = data.aws_ami.ubuntu.id
  instance_type = "t3a.large"
  subnet_id = var.subnet_id
  vpc_security_group_ids = [aws_security_group.api.id]
  iam_instance_profile = aws_iam_instance_profile.ec2.name
  key_name = var.ssh_key_name
  monitoring = true
  root_block_device {
    volume_size = 30
    volume_type = "gp3"
    encrypted = true
    delete_on_termination = false
  }
  metadata_options {
    http_endpoint = "enabled"
    http_tokens = "required"
    http_put_response_hop_limit = 1
  }
  user_data = templatefile("${path.module}/../ec2/cloud-init.yaml", { api_domain = var.api_domain })
  user_data_replace_on_change = true
  tags = { Name = "${var.project_tag}-api", Project = var.project_tag }
}
