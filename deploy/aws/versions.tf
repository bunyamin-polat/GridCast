terraform {
  required_version = ">= 1.11"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 6.75"
    }
  }
}

provider "aws" {
  region = var.region

  # Every resource has this name, so nothing is forgotten in the bill.
  default_tags {
    tags = { Project = "gridcast" }
  }
}
