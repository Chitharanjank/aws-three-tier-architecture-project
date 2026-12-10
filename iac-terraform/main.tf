################## VPC ######################
resource "aws_vpc" "custom-vpc" {
  cidr_block = var.vpc-cidr
  
  tags = {
    Name = var.vpc-name
  }
}


############## Internet Gate Way ###################
resource "aws_internet_gateway" "custom-igw" {
  vpc_id = aws_vpc.custom-vpc.id
  
  tags = {
    Name = "my-igw"
  }
}


############### Subnets ############################
resource "aws_subnet" "public-subnet-1" {
  vpc_id     = aws_vpc.custom-vpc.id
  cidr_block = "10.0.1.0/24"
  availability_zone = "us-east-1a"

  tags = {
    Name = "public-subenet-1"
  }
}

resource "aws_subnet" "public-subnet-2" {
  vpc_id     = aws_vpc.custom-vpc.id
  cidr_block = "10.0.2.0/24"
  availability_zone = "us-east-1b"


  tags = {
    Name = "public-subenet-2"
  }
}

resource "aws_subnet" "private-subnet-1" {
  vpc_id     = aws_vpc.custom-vpc.id
  cidr_block = "10.0.3.0/24"
  availability_zone = "us-east-1a"


  tags = {
    Name = "private-subenet-1"
  }
}

resource "aws_subnet" "private-subnet-2" {
  vpc_id     = aws_vpc.custom-vpc.id
  cidr_block = "10.0.4.0/24"
  availability_zone = "us-east-1b"

  tags = {
    Name = "private-subenet-2"
  }
}

resource "aws_subnet" "private-subnet-3" {
  vpc_id     = aws_vpc.custom-vpc.id
  cidr_block = "10.0.5.0/24"
  availability_zone = "us-east-1a"

  tags = {
    Name = "private-subenet-3"
  }
}

resource "aws_subnet" "private-subnet-4" {
  vpc_id     = aws_vpc.custom-vpc.id
  cidr_block = "10.0.6.0/24"
  availability_zone = "us-east-1b"

  tags = {
    Name = "private-subenet-4"
  }
}


################ Public Routetable ####################
resource "aws_route_table" "custom-public-rt" {
  vpc_id = aws_vpc.custom-vpc.id

  route {
    cidr_block = "0.0.0.0/0"
    gateway_id = aws_internet_gateway.custom-igw.id
  }

  tags = {
    Name = "my-public-rt"
  }
}

resource "aws_route_table_association" "public-rt-as" {
  for_each = {
    public-subnet1 = aws_subnet.public-subnet-1.id,
    public-subnet2 = aws_subnet.public-subnet-2.id,
  }

  subnet_id      = each.value
  route_table_id = aws_route_table.custom-public-rt.id
}

##################### NAT Gateway #######################
resource "aws_eip" "eip" {
  domain   = "vpc"
}

resource "aws_nat_gateway" "custom-nat" {
  allocation_id = aws_eip.eip.id
  subnet_id     = aws_subnet.public-subnet-1.id

  tags = {
    Name = "my-nat-gtw"
  }
}


################### Private Routetables ########################
resource "aws_route_table" "custom-private-rt-1" {
  vpc_id = aws_vpc.custom-vpc.id
  
  route {
    cidr_block = "0.0.0.0/0"
    gateway_id = aws_nat_gateway.custom-nat.id
  }

  tags = {
    Name = "Private-RT-1"
  }
}

resource "aws_route_table_association" "private-rt-1-as" {
  for_each = {
    private-subnet1 = aws_subnet.private-subnet-1.id,
    private-subnet2 = aws_subnet.private-subnet-2.id,
  }

  subnet_id      = each.value
  route_table_id = aws_route_table.custom-private-rt-1.id
}

resource "aws_route_table" "custom-private-rt-2" {
  vpc_id = aws_vpc.custom-vpc.id
  
  route {
    cidr_block = "0.0.0.0/0"
    gateway_id = aws_nat_gateway.custom-nat.id
  }

  tags = {
    Name = "Private-RT-2"
  }
}

resource "aws_route_table_association" "private-rt-2-as" {
  for_each = {
    private-subnet3 = aws_subnet.private-subnet-3.id,
    private-subnet4 = aws_subnet.private-subnet-4.id,
  }

  subnet_id      = each.value
  route_table_id = aws_route_table.custom-private-rt-2.id
}

############## S3 ######################
resource "aws_s3_bucket" "s3" {
  bucket = var.s3-bucket
}
