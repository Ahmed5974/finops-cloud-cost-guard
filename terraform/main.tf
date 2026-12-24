terraform {
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 5.0"
    }
  }
}

provider "aws" {
  region = "ap-southeast-2"
}

data "aws_ami" "al2023" {
  most_recent = true
  owners      = ["amazon"]

  filter {
    name   = "name"
    values = ["al2023-ami-2023*-x86_64"]
  }
}

data "aws_availability_zones" "available" {
  state = "available"
}

# 1. Two Development EC2 Instances (Auto-Stop Enabled)
resource "aws_instance" "dev_servers" {
  count         = 2
  ami           = data.aws_ami.al2023.id
  instance_type = "t3.micro"

  tags = {
    Name        = "FinOps-Dev-Server-${count.index + 1}"
    Environment = "Dev"
    AutoStop    = "True"
  }
}

# 2. One Production EC2 Instance (Protected Guardrail)
resource "aws_instance" "prod_server" {
  ami           = data.aws_ami.al2023.id
  instance_type = "t3.micro"

  tags = {
    Name        = "FinOps-Prod-Server"
    Environment = "Prod"
    Protection  = "DoNotDelete"
  }
}

# 3. One Unattached (Orphaned) EBS Volume (8 GB gp3)
resource "aws_ebs_volume" "orphan_volume" {
  availability_zone = data.aws_availability_zones.available.names[0]
  size              = 8
  type              = "gp3"

  tags = {
    Name        = "FinOps-Orphaned-EBS-Volume"
    Environment = "Dev"
  }
}

# 4. One Unassociated (Idle) Elastic IP
resource "aws_eip" "orphan_eip" {
  domain = "vpc"

  tags = {
    Name        = "FinOps-Orphaned-EIP"
    Environment = "Dev"
  }
}
