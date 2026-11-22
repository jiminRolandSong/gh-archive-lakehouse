# 측정용 EC2 (ADR-017). create_ec2 = true일 때만 만든다.
# 접속은 SSM Session Manager로 한다. SSH 키와 인바운드 포트는 없다.

data "aws_ssm_parameter" "al2023" {
  count = var.create_ec2 ? 1 : 0

  name = "/aws/service/ami-amazon-linux-latest/al2023-ami-kernel-default-x86_64"
}

data "aws_vpc" "default" {
  count = var.create_ec2 ? 1 : 0

  default = true
}

# 이 인스턴스 종류를 제공하는 가용 영역 중 첫 번째를 쓴다.
data "aws_ec2_instance_type_offerings" "bench" {
  count = var.create_ec2 ? 1 : 0

  location_type = "availability-zone"

  filter {
    name   = "instance-type"
    values = [var.instance_type]
  }
}

data "aws_subnet" "bench" {
  count = var.create_ec2 ? 1 : 0

  vpc_id            = data.aws_vpc.default[0].id
  availability_zone = sort(data.aws_ec2_instance_type_offerings.bench[0].locations)[0]
  default_for_az    = true
}

resource "aws_security_group" "bench" {
  count = var.create_ec2 ? 1 : 0

  name        = "gh-archive-spike-bench"
  description = "Benchmark EC2: no inbound, all outbound (SSM, S3)"
  vpc_id      = data.aws_vpc.default[0].id

  egress {
    from_port   = 0
    to_port     = 0
    protocol    = "-1"
    cidr_blocks = ["0.0.0.0/0"]
  }
}

data "aws_iam_policy_document" "ec2_assume" {
  statement {
    actions = ["sts:AssumeRole"]

    principals {
      type        = "Service"
      identifiers = ["ec2.amazonaws.com"]
    }
  }
}

resource "aws_iam_role" "bench" {
  count = var.create_ec2 ? 1 : 0

  name               = "gh-archive-spike-bench"
  assume_role_policy = data.aws_iam_policy_document.ec2_assume.json
}

resource "aws_iam_role_policy_attachment" "bench_ssm" {
  count = var.create_ec2 ? 1 : 0

  role       = aws_iam_role.bench[0].name
  policy_arn = "arn:aws:iam::aws:policy/AmazonSSMManagedInstanceCore"
}

# raw 버킷은 읽기만, 스파이크 버킷은 읽기·쓰기.
data "aws_iam_policy_document" "bench_s3" {
  statement {
    sid       = "ReadRaw"
    actions   = ["s3:GetObject", "s3:ListBucket"]
    resources = [data.aws_s3_bucket.raw.arn, "${data.aws_s3_bucket.raw.arn}/*"]
  }

  statement {
    sid       = "ReadWriteSpike"
    actions   = ["s3:GetObject", "s3:PutObject", "s3:DeleteObject", "s3:ListBucket"]
    resources = [aws_s3_bucket.spike.arn, "${aws_s3_bucket.spike.arn}/*"]
  }
}

resource "aws_iam_role_policy" "bench_s3" {
  count = var.create_ec2 ? 1 : 0

  name   = "s3-access"
  role   = aws_iam_role.bench[0].id
  policy = data.aws_iam_policy_document.bench_s3.json
}

resource "aws_iam_instance_profile" "bench" {
  count = var.create_ec2 ? 1 : 0

  name = "gh-archive-spike-bench"
  role = aws_iam_role.bench[0].name
}

resource "aws_instance" "bench" {
  count = var.create_ec2 ? 1 : 0

  ami                         = data.aws_ssm_parameter.al2023[0].value
  instance_type               = var.instance_type
  subnet_id                   = data.aws_subnet.bench[0].id
  vpc_security_group_ids      = [aws_security_group.bench[0].id]
  iam_instance_profile        = aws_iam_instance_profile.bench[0].name
  associate_public_ip_address = true

  # OS에서 shutdown하면 종료(terminate)가 아니라 중지(stop)한다.
  # 중지 상태에서는 컴퓨트 요금이 없고 디스크 요금만 남는다.
  instance_initiated_shutdown_behavior = "stop"

  metadata_options {
    http_tokens = "required"
  }

  # ADR-017: gp3 50GB 기본 성능. 결과의 하드웨어 칸에 그대로 기록한다.
  root_block_device {
    volume_type           = "gp3"
    volume_size           = 50
    iops                  = 3000
    throughput            = 125
    encrypted             = true
    delete_on_termination = true
  }

  user_data = templatefile("${path.module}/user_data.sh.tftpl", {
    auto_shutdown_minutes = var.auto_shutdown_minutes
  })
  user_data_replace_on_change = true

  tags = {
    Name = "gh-archive-spike-bench"
  }
}
