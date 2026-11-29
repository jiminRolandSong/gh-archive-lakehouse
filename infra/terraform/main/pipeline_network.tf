# 매일 작업(MWAA Serverless) 워커용 사설 VPC와 NAT 인스턴스 (ADR-003).
#
# - 워커는 사설 서브넷 2개(use1-az3 제외)에 뜬다. 인터넷으로 바로 나가는 경로는 없다.
# - 사설 서브넷의 기본 경로 → NAT 인스턴스 1대(공개 서브넷) → 인터넷 게이트웨이.
#   Athena·Glue·STS API와 Claude API(인사이트)가 모두 NAT로 나간다.
# - S3는 무료 게이트웨이 엔드포인트로 보낸다 (NAT 데이터 요금을 아끼고, 대부분의 데이터가 S3다).
# - 인터페이스 엔드포인트는 두지 않는다 (6개 × 2 AZ면 월 약 $88, ADR-003).
# - NAT는 1대다 (하루 1회 배치). 하드웨어 고장은 CloudWatch 알람의 자동 복구(recover)가,
#   OS가 멈춘 경우는 자동 재부팅이 맡는다. 그래도 안 되면 그날 작업이 실패하고 알림이 간다.
# 측정용 EC2 네트워크(bench_network.tf, 10.20.0.0/16)와는 별개다.

locals {
  pipeline_cidr = "10.40.0.0/16"
}

# us-east-1의 use1-az3는 MWAA Serverless가 지원하지 않는다 (스파이크 #2).
data "aws_availability_zones" "pipeline" {
  state            = "available"
  exclude_zone_ids = ["use1-az3"]
}

resource "aws_vpc" "pipeline" {
  cidr_block           = local.pipeline_cidr
  enable_dns_support   = true
  enable_dns_hostnames = true

  tags = { Name = "gh-archive-pipeline" }
}

resource "aws_internet_gateway" "pipeline" {
  vpc_id = aws_vpc.pipeline.id

  tags = { Name = "gh-archive-pipeline" }
}

# ---------- 공개 서브넷: NAT 인스턴스만 ----------

resource "aws_subnet" "pipeline_public" {
  vpc_id            = aws_vpc.pipeline.id
  cidr_block        = "10.40.0.0/24"
  availability_zone = data.aws_availability_zones.pipeline.names[0]

  tags = { Name = "gh-archive-pipeline-public" }
}

resource "aws_route_table" "pipeline_public" {
  vpc_id = aws_vpc.pipeline.id

  route {
    cidr_block = "0.0.0.0/0"
    gateway_id = aws_internet_gateway.pipeline.id
  }

  tags = { Name = "gh-archive-pipeline-public" }
}

resource "aws_route_table_association" "pipeline_public" {
  subnet_id      = aws_subnet.pipeline_public.id
  route_table_id = aws_route_table.pipeline_public.id
}

# ---------- 사설 서브넷 2개: MWAA 워커 ----------

resource "aws_subnet" "pipeline_private" {
  count = 2

  vpc_id            = aws_vpc.pipeline.id
  cidr_block        = "10.40.${count.index + 10}.0/24"
  availability_zone = data.aws_availability_zones.pipeline.names[count.index]

  tags = { Name = "gh-archive-pipeline-private-${count.index + 1}" }
}

resource "aws_route_table" "pipeline_private" {
  vpc_id = aws_vpc.pipeline.id

  # 인터넷과 AWS API(S3 제외)는 NAT 인스턴스로
  route {
    cidr_block           = "0.0.0.0/0"
    network_interface_id = aws_instance.nat.primary_network_interface_id
  }

  tags = { Name = "gh-archive-pipeline-private" }
}

resource "aws_route_table_association" "pipeline_private" {
  count = 2

  subnet_id      = aws_subnet.pipeline_private[count.index].id
  route_table_id = aws_route_table.pipeline_private.id
}

# S3는 게이트웨이 엔드포인트 (무료). 사설 라우트 테이블에 S3 경로가 붙는다.
resource "aws_vpc_endpoint" "pipeline_s3" {
  vpc_id            = aws_vpc.pipeline.id
  service_name      = "com.amazonaws.${var.region}.s3"
  vpc_endpoint_type = "Gateway"
  route_table_ids   = [aws_route_table.pipeline_private.id]

  tags = { Name = "gh-archive-pipeline-s3" }
}

# MWAA 워커 보안 그룹. 문서 요구: 자기 자신 인바운드 전체 + 아웃바운드 전체.
resource "aws_security_group" "pipeline_workers" {
  name        = "gh-archive-pipeline-workers"
  description = "MWAA Serverless workers"
  vpc_id      = aws_vpc.pipeline.id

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

# ---------- NAT 인스턴스 ----------

# Amazon Linux 2023 arm64 (t4g는 Graviton). AMI는 만들 때 한 번 고르고, 새 AMI가 나와도
# 인스턴스를 바꾸지 않는다 (lifecycle ignore_changes). OS 업데이트는 인스턴스를 다시 만들 때.
data "aws_ssm_parameter" "al2023_arm64" {
  name = "/aws/service/ami-amazon-linux-latest/al2023-ami-kernel-default-arm64"
}

resource "aws_security_group" "nat" {
  name        = "gh-archive-pipeline-nat"
  description = "NAT instance: forward traffic from the pipeline VPC"
  vpc_id      = aws_vpc.pipeline.id

  # VPC 안에서 오는 것만 받는다. 인터넷에서 들어오는 포트는 열지 않는다 (SSH 없음).
  ingress {
    from_port   = 0
    to_port     = 0
    protocol    = "-1"
    cidr_blocks = [local.pipeline_cidr]
  }

  egress {
    from_port   = 0
    to_port     = 0
    protocol    = "-1"
    cidr_blocks = ["0.0.0.0/0"]
  }
}

resource "aws_instance" "nat" {
  ami                    = data.aws_ssm_parameter.al2023_arm64.value
  instance_type          = "t4g.nano"
  subnet_id              = aws_subnet.pipeline_public.id
  vpc_security_group_ids = [aws_security_group.nat.id]

  # 다른 주소로 가는 패킷을 대신 전달하려면 꺼야 한다
  source_dest_check = false

  # 부팅할 때 공인 IPv4를 받는다. user_data가 dnf로 패키지를 받으려면 부팅 직후 인터넷이 필요하다
  # (탄력적 IP는 인스턴스가 뜬 뒤에 붙어서 첫 부팅에 늦다). 자동 복구 때도 같은 IP가 유지된다.
  associate_public_ip_address = true

  user_data                   = file("${path.module}/nat_user_data.sh")
  user_data_replace_on_change = true

  metadata_options {
    http_tokens = "required" # IMDSv2만
  }

  root_block_device {
    volume_type = "gp3"
    volume_size = 8
    encrypted   = true
  }

  tags = { Name = "gh-archive-pipeline-nat" }

  lifecycle {
    ignore_changes = [ami]
  }
}

# 하드웨어(호스트) 고장: 같은 인스턴스·IP·네트워크 카드로 다른 호스트에서 다시 켠다.
# 라우트가 네트워크 카드를 가리키므로 바꿀 것이 없다.
resource "aws_cloudwatch_metric_alarm" "nat_recover" {
  alarm_name          = "gh-archive-nat-recover"
  alarm_description   = "NAT 인스턴스 시스템 상태 점검 실패 → 자동 복구"
  namespace           = "AWS/EC2"
  metric_name         = "StatusCheckFailed_System"
  dimensions          = { InstanceId = aws_instance.nat.id }
  statistic           = "Maximum"
  period              = 60
  evaluation_periods  = 2
  comparison_operator = "GreaterThanOrEqualToThreshold"
  threshold           = 1
  alarm_actions = [
    "arn:aws:automate:${var.region}:ec2:recover",
    aws_sns_topic.ingest_alerts.arn,
  ]
}

# OS가 멈춤(인스턴스 상태 점검 실패): 재부팅한다. 패킷 전달 설정은 user_data가 저장해 두어 재부팅 뒤에도 유지된다.
resource "aws_cloudwatch_metric_alarm" "nat_reboot" {
  alarm_name          = "gh-archive-nat-reboot"
  alarm_description   = "NAT 인스턴스 상태 점검 실패 → 자동 재부팅"
  namespace           = "AWS/EC2"
  metric_name         = "StatusCheckFailed_Instance"
  dimensions          = { InstanceId = aws_instance.nat.id }
  statistic           = "Maximum"
  period              = 60
  evaluation_periods  = 3
  comparison_operator = "GreaterThanOrEqualToThreshold"
  threshold           = 1
  alarm_actions = [
    "arn:aws:automate:${var.region}:ec2:reboot",
    aws_sns_topic.ingest_alerts.arn,
  ]
}
