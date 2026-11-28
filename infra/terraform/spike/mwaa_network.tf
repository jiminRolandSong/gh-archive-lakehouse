# 스파이크 #2 후속: MWAA Serverless 워커용 사설 VPC (인터넷 없음).
# 첫 실행에서 VPC 없이 띄운 워커는 S3·STS만 닿고 Athena·Glue는 연결 타임아웃이었다.
# 그래서 Athena·Glue를 VPC 엔드포인트로 연결한다 (NAT 없이, 문서의 "private routing" 구성).
# create_mwaa_vpc = true일 때만 만든다. 인터페이스 엔드포인트는 켜 둔 시간만큼 과금되므로
# 스파이크가 끝나면 바로 destroy한다 (6개 × 2 AZ × 약 $0.01/시간).

# us-east-1의 use1-az3는 MWAA Serverless가 지원하지 않는다.
data "aws_availability_zones" "mwaa" {
  count = var.create_mwaa_vpc ? 1 : 0

  state            = "available"
  exclude_zone_ids = ["use1-az3"]
}

resource "aws_vpc" "mwaa" {
  count = var.create_mwaa_vpc ? 1 : 0

  cidr_block           = "10.30.0.0/16"
  enable_dns_support   = true
  enable_dns_hostnames = true # 인터페이스 엔드포인트의 private DNS에 필요

  tags = { Name = "gh-archive-spike-mwaa" }
}

resource "aws_subnet" "mwaa_private" {
  count = var.create_mwaa_vpc ? 2 : 0

  vpc_id            = aws_vpc.mwaa[0].id
  cidr_block        = "10.30.${count.index + 10}.0/24"
  availability_zone = data.aws_availability_zones.mwaa[0].names[count.index]

  tags = { Name = "gh-archive-spike-mwaa-private-${count.index + 1}" }
}

# 인터넷 게이트웨이·NAT 경로가 없는 라우트 테이블. S3 게이트웨이 엔드포인트 경로만 붙는다.
resource "aws_route_table" "mwaa_private" {
  count = var.create_mwaa_vpc ? 1 : 0

  vpc_id = aws_vpc.mwaa[0].id

  tags = { Name = "gh-archive-spike-mwaa-private" }
}

resource "aws_route_table_association" "mwaa_private" {
  count = var.create_mwaa_vpc ? 2 : 0

  subnet_id      = aws_subnet.mwaa_private[count.index].id
  route_table_id = aws_route_table.mwaa_private[0].id
}

# 문서 요구: 자기 자신을 참조하는 인바운드 전체 허용 + 아웃바운드 전체 허용.
resource "aws_security_group" "mwaa" {
  count = var.create_mwaa_vpc ? 1 : 0

  name        = "gh-archive-spike-mwaa"
  description = "MWAA Serverless workers and VPC endpoints"
  vpc_id      = aws_vpc.mwaa[0].id

  ingress {
    from_port = 0
    to_port   = 0
    protocol  = "-1"
    self      = true
  }

  egress {
    from_port   = 0
    to_port     = 0
    protocol    = "-1"
    cidr_blocks = ["0.0.0.0/0"]
  }
}

# S3는 게이트웨이 엔드포인트 (무료).
resource "aws_vpc_endpoint" "mwaa_s3" {
  count = var.create_mwaa_vpc ? 1 : 0

  vpc_id            = aws_vpc.mwaa[0].id
  service_name      = "com.amazonaws.${var.region}.s3"
  vpc_endpoint_type = "Gateway"
  route_table_ids   = [aws_route_table.mwaa_private[0].id]
}

locals {
  # logs·monitoring·kms: 문서의 사설 VPC 템플릿에 있는 것
  # athena·glue·sts: dbt-athena와 run_dbt.py가 부르는 것
  mwaa_interface_endpoints = var.create_mwaa_vpc ? toset(["logs", "monitoring", "kms", "athena", "glue", "sts"]) : toset([])
}

resource "aws_vpc_endpoint" "mwaa_interface" {
  for_each = local.mwaa_interface_endpoints

  vpc_id              = aws_vpc.mwaa[0].id
  service_name        = "com.amazonaws.${var.region}.${each.key}"
  vpc_endpoint_type   = "Interface"
  private_dns_enabled = true
  subnet_ids          = aws_subnet.mwaa_private[*].id
  security_group_ids  = [aws_security_group.mwaa[0].id]

  tags = { Name = "gh-archive-spike-mwaa-${each.key}" }
}
