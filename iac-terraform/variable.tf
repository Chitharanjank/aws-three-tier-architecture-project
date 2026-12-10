variable "vpc-name" {
  default = "3-tier-architecture-vpc"
  type = string
  description = "VPC name tag"
}

variable "vpc-cidr" {
  default = "10.0.0.0/16"
  type = string
  description = "vpc cidr"
}
