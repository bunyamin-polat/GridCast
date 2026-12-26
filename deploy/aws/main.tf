# One server that runs the whole project, in the same way as on your own computer.
# Nobody can reach it from the internet. `make cloud-open` opens a private tunnel to it.

# --- Network: one small part of the cloud, with a way out to the internet -------------------------

data "aws_availability_zones" "available" {
  state = "available"
}

resource "aws_vpc" "this" {
  cidr_block           = "10.20.0.0/24"
  enable_dns_hostnames = true
  tags                 = { Name = "gridcast" }
}

resource "aws_internet_gateway" "this" {
  vpc_id = aws_vpc.this.id
  tags   = { Name = "gridcast" }
}

resource "aws_subnet" "this" {
  vpc_id            = aws_vpc.this.id
  cidr_block        = aws_vpc.this.cidr_block
  availability_zone = data.aws_availability_zones.available.names[0]
  tags              = { Name = "gridcast" }
}

resource "aws_route_table" "this" {
  vpc_id = aws_vpc.this.id
  tags   = { Name = "gridcast" }

  route {
    cidr_block = "0.0.0.0/0"
    gateway_id = aws_internet_gateway.this.id
  }
}

resource "aws_route_table_association" "this" {
  subnet_id      = aws_subnet.this.id
  route_table_id = aws_route_table.this.id
}

resource "aws_security_group" "server" {
  name_prefix = "gridcast-"
  description = "Out to the internet, nothing in"
  vpc_id      = aws_vpc.this.id

  # Empty on purpose: no port is open, not even for SSH.
  ingress = []

  egress {
    description = "Data sources, packages and AWS itself"
    from_port   = 0
    to_port     = 0
    protocol    = "-1"
    cidr_blocks = ["0.0.0.0/0"]
  }

  lifecycle {
    create_before_destroy = true
  }
}

# --- What the server may do -----------------------------------------------------------------------

data "aws_iam_policy_document" "server_may_use_role" {
  statement {
    actions = ["sts:AssumeRole"]

    principals {
      type        = "Service"
      identifiers = ["ec2.amazonaws.com"]
    }
  }
}

resource "aws_iam_role" "server" {
  name_prefix        = "gridcast-"
  assume_role_policy = data.aws_iam_policy_document.server_may_use_role.json
}

# Session Manager makes the tunnel, so we need no open port and no SSH key.
resource "aws_iam_role_policy_attachment" "session_manager" {
  role       = aws_iam_role.server.name
  policy_arn = "arn:aws:iam::aws:policy/AmazonSSMManagedInstanceCore"
}

resource "aws_iam_instance_profile" "server" {
  name_prefix = "gridcast-"
  role        = aws_iam_role.server.name
}

# --- The backup, only when there is one -----------------------------------------------------------

locals {
  backup_files = var.backup == null ? toset([]) : fileset(var.backup, "*")
}

resource "aws_s3_bucket" "backup" {
  count = var.backup == null ? 0 : 1

  bucket_prefix = "gridcast-"
  force_destroy = true # it only holds a copy, the original stays on your computer
}

resource "aws_s3_bucket_public_access_block" "backup" {
  count = length(aws_s3_bucket.backup)

  bucket                  = aws_s3_bucket.backup[0].id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_object" "backup" {
  for_each = local.backup_files

  bucket      = aws_s3_bucket.backup[0].id
  key         = "backup/${each.value}"
  source      = "${var.backup}/${each.value}"
  source_hash = filemd5("${var.backup}/${each.value}")
}

data "aws_iam_policy_document" "read_backup" {
  count = length(aws_s3_bucket.backup)

  statement {
    actions   = ["s3:ListBucket"]
    resources = [aws_s3_bucket.backup[0].arn]
  }

  statement {
    actions   = ["s3:GetObject"]
    resources = ["${aws_s3_bucket.backup[0].arn}/*"]
  }
}

resource "aws_iam_role_policy" "read_backup" {
  count = length(aws_s3_bucket.backup)

  name_prefix = "read-backup-"
  role        = aws_iam_role.server.id
  policy      = data.aws_iam_policy_document.read_backup[0].json
}

# --- The server -----------------------------------------------------------------------------------

data "aws_ssm_parameter" "ubuntu" {
  name = "/aws/service/canonical/ubuntu/server/24.04/stable/current/arm64/hvm/ebs-gp3/ami-id"
}

resource "aws_instance" "server" {
  ami                         = data.aws_ssm_parameter.ubuntu.insecure_value
  instance_type               = var.instance_type
  subnet_id                   = aws_subnet.this.id
  vpc_security_group_ids      = [aws_security_group.server.id]
  iam_instance_profile        = aws_iam_instance_profile.server.name
  associate_public_ip_address = true # only to get out, a private way out costs 38 dollars a month

  # setup.sh switches the server off after `hours`. Off means deleted here, so it costs nothing.
  instance_initiated_shutdown_behavior = "terminate"

  user_data = join("\n", [
    "#!/bin/bash",
    "export GIT_REF='${var.git_ref}' HOURS='${var.hours}'",
    "export BACKUP_FROM='${var.backup == null ? "" : "s3://${aws_s3_bucket.backup[0].id}/backup"}'",
    file("${path.module}/setup.sh"),
  ])

  root_block_device {
    volume_type = "gp3"
    volume_size = 40
    encrypted   = true
  }

  # Programs must ask for a token before they get the rights of the server.
  metadata_options {
    http_endpoint = "enabled"
    http_tokens   = "required"
  }

  tags = { Name = "gridcast" }

  lifecycle {
    # A newer Ubuntu or another setting must not replace a server that has data.
    ignore_changes = [ami, user_data]
  }

  depends_on = [
    aws_iam_role_policy.read_backup,
    aws_iam_role_policy_attachment.session_manager,
    aws_route_table_association.this,
    aws_s3_object.backup,
  ]
}

# --- A message before it gets expensive -----------------------------------------------------------

resource "aws_budgets_budget" "monthly" {
  count = var.alert_email == "" ? 0 : 1

  name         = "gridcast"
  budget_type  = "COST"
  time_unit    = "MONTHLY"
  limit_amount = tostring(var.budget)
  limit_unit   = "USD"

  dynamic "notification" {
    for_each = [50, 100]

    content {
      notification_type          = "ACTUAL"
      comparison_operator        = "GREATER_THAN"
      threshold                  = notification.value
      threshold_type             = "PERCENTAGE"
      subscriber_email_addresses = [var.alert_email]
    }
  }
}
