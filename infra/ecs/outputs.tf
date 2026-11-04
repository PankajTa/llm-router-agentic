output "cluster_name" {
  value = aws_ecs_cluster.router.name
}

output "service_name" {
  value = aws_ecs_service.router.name
}

output "vpc_id" {
  value = aws_vpc.router.id
}
