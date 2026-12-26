variable "region" {
  description = "Where the server runs."
  type        = string
  default     = "eu-central-1" # Frankfurt
}

variable "instance_type" {
  description = "The size of the server. All services together need about 4 GB of memory, and 8 GB leaves room for training."
  type        = string
  default     = "t4g.large"

  validation {
    condition     = can(regex("^[a-z]+[0-9]+g[a-z]*\\.", var.instance_type))
    error_message = "Choose a type with an ARM processor, such as t4g.large. The server image is for ARM."
  }
}

variable "hours" {
  description = "The server deletes itself after this many hours, in case somebody forgets it. 0 means never."
  type        = number
  default     = 72

  validation {
    condition     = var.hours >= 0 && floor(var.hours) == var.hours
    error_message = "Use a whole number of hours."
  }
}

variable "git_ref" {
  description = "The branch or tag of the repository that runs on the server."
  type        = string
  default     = "main"

  validation {
    condition     = can(regex("^[A-Za-z0-9._/-]+$", var.git_ref))
    error_message = "This is not the name of a branch or tag."
  }
}

variable "backup" {
  description = "A folder made by `make backup`. The server starts with these forecasts and models. Without it, the server downloads the data and trains its own models."
  type        = string
  default     = null
}

variable "alert_email" {
  description = "Gets a message when the costs of this month reach half of the budget and all of it. Empty means no message."
  type        = string
  default     = ""
}

variable "budget" {
  description = "The budget for one month in US dollars. It only sends messages and does not stop anything."
  type        = number
  default     = 10
}
