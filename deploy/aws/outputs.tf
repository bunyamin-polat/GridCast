output "instance_id" {
  description = "The scripts in this folder use it to find the server."
  value       = aws_instance.server.id
}

output "region" {
  description = "Where the server runs."
  value       = var.region
}

output "what_next" {
  description = "What to do after `make cloud-up`."
  value       = <<-TEXT
    The server installs everything now. This takes 5 to 15 minutes.
      make cloud-log    watch it, until it says "GridCast is ready"
      make cloud-open   open the page, MLflow, Prefect and Grafana on your computer
      make cloud-down   delete everything again
    ${var.hours == 0 ? "It runs until you delete it." : "It deletes itself after ${var.hours} hours."}
  TEXT
}
