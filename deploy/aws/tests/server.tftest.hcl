# Runs without an AWS account: the provider is replaced by a made-up one. `make check-cloud`

mock_provider "aws" {
  override_during = plan

  mock_data "aws_availability_zones" {
    defaults = { names = ["eu-central-1a"] }
  }

  mock_data "aws_iam_policy_document" {
    defaults = { json = "{\"Version\":\"2012-10-17\",\"Statement\":[]}" }
  }
}

run "nobody_can_get_in_and_nothing_is_forgotten" {
  command = plan

  assert {
    condition     = length(aws_security_group.server.ingress) == 0
    error_message = "No port may be open."
  }

  assert {
    condition     = aws_instance.server.instance_initiated_shutdown_behavior == "terminate"
    error_message = "A server that switches itself off must be deleted, or its disk still costs money."
  }

  assert {
    condition     = strcontains(aws_instance.server.user_data, "HOURS='72'")
    error_message = "The server must delete itself after three days, unless somebody changes it."
  }

  assert {
    condition     = strcontains(aws_instance.server.user_data, "gridcast-end.timer")
    error_message = "The end must be a timer with a date. `shutdown +minutes` is forgotten after a restart."
  }

  assert {
    condition     = strcontains(aws_instance.server.user_data, "make start-published || make start\n")
    error_message = "The server must use the published image, and build its own only for a branch."
  }

  assert {
    condition     = aws_instance.server.metadata_options[0].http_tokens == "required"
    error_message = "The rights of the server need a token."
  }

  assert {
    condition     = aws_instance.server.root_block_device[0].encrypted
    error_message = "The disk must be encrypted."
  }
}

run "a_new_user_needs_no_backup_and_no_email" {
  command = plan

  assert {
    condition     = length(aws_s3_bucket.backup) == 0 && length(aws_budgets_budget.monthly) == 0
    error_message = "Without a backup there is no bucket, and without an address there is no message."
  }

  assert {
    condition     = strcontains(aws_instance.server.user_data, "BACKUP_FROM=''")
    error_message = "The server must train its own models."
  }
}

run "a_backup_stays_private" {
  command = plan

  variables {
    backup      = "./tests/backup"
    alert_email = "somebody@example.com"
  }

  assert {
    condition     = join(",", keys(aws_s3_object.backup)) == "gridcast.dump"
    error_message = "Every file of the backup must be copied."
  }

  assert {
    condition     = aws_s3_bucket_public_access_block.backup[0].restrict_public_buckets
    error_message = "The backup must not be public."
  }

  assert {
    condition     = length(aws_budgets_budget.monthly[0].notification) == 2
    error_message = "There must be a message at half of the budget and at all of it."
  }
}

run "the_server_image_is_for_arm" {
  command = plan

  variables {
    instance_type = "t3.large"
  }

  expect_failures = [var.instance_type]
}

run "a_branch_name_cannot_hide_a_command" {
  command = plan

  variables {
    git_ref = "main'; curl example.com"
  }

  expect_failures = [var.git_ref]
}

run "everything_can_be_created_together" {
  command = apply

  variables {
    backup      = "./tests/backup"
    alert_email = "somebody@example.com"
  }

  assert {
    condition     = output.instance_id != ""
    error_message = "The scripts need the id of the server."
  }
}
