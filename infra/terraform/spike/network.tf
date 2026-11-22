# 측정용 EC2 전용 네트워크 (create_ec2 = true일 때만).
# 이 계정의 us-east-1에는 기본 VPC가 없어서 직접 만든다. 모두 무료 리소스이고 NAT 게이트웨이는 쓰지 않는다.
# EC2는 공인 IP로 인터넷 게이트웨이를 통해 SSM, S3, GitHub, PyPI에 나간다. 인바운드는 열지 않는다.

# 이 인스턴스 종류를 제공하는 가용 영역 중 첫 번째에 서브넷을 만든다.
data "aws_ec2_instance_type_offerings" "bench" {
  count = var.create_ec2 ? 1 : 0

  location_type = "availability-zone"

  filter {
    name   = "instance-type"
    values = [var.instance_type]
  }
}

resource "aws_vpc" "bench" {
  count = var.create_ec2 ? 1 : 0

  cidr_block           = "10.20.0.0/16"
  enable_dns_support   = true
  enable_dns_hostnames = true

  tags = {
    Name = "gh-archive-spike-bench"
  }
}

resource "aws_internet_gateway" "bench" {
  count = var.create_ec2 ? 1 : 0

  vpc_id = aws_vpc.bench[0].id
}

resource "aws_subnet" "bench" {
  count = var.create_ec2 ? 1 : 0

  vpc_id                  = aws_vpc.bench[0].id
  cidr_block              = "10.20.1.0/24"
  availability_zone       = sort(data.aws_ec2_instance_type_offerings.bench[0].locations)[0]
  map_public_ip_on_launch = true
}

resource "aws_route_table" "bench" {
  count = var.create_ec2 ? 1 : 0

  vpc_id = aws_vpc.bench[0].id

  route {
    cidr_block = "0.0.0.0/0"
    gateway_id = aws_internet_gateway.bench[0].id
  }
}

resource "aws_route_table_association" "bench" {
  count = var.create_ec2 ? 1 : 0

  subnet_id      = aws_subnet.bench[0].id
  route_table_id = aws_route_table.bench[0].id
}
