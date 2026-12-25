# 측정용 EC2 (ADR-017). create_bench_ec2 = true일 때만 만든다. 1단계 스파이크 ec2.tf를 옮겨 왔다.
# 접속은 SSM Session Manager로 한다. SSH 키와 인바운드 포트는 없다.

data "aws_ssm_parameter" "al2023" {
  count = var.create_bench_ec2 ? 1 : 0

  name = "/aws/service/ami-amazon-linux-latest/al2023-ami-kernel-default-x86_64"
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
  count = var.create_bench_ec2 ? 1 : 0

  name               = "gh-archive-bench"
  assume_role_policy = data.aws_iam_policy_document.ec2_assume.json
}

resource "aws_iam_role_policy_attachment" "bench_ssm" {
  count = var.create_bench_ec2 ? 1 : 0

  role       = aws_iam_role.bench[0].name
  policy_arn = "arn:aws:iam::aws:policy/AmazonSSMManagedInstanceCore"
}

# 측정에 필요한 것만 준다.
# - raw·lake 버킷 읽기: 로컬 사본(DuckDB·PG)을 만든다
# - Athena 쿼리 실행: gh-archive workgroup에서만
# - Athena 결과 쓰기: lake 버킷 athena-results/ 아래만
# - Glue 읽기: Athena가 테이블 정의를 읽는다
# - 결과 올리기: lake 버킷 bench-results/ 아래만 (정식 결과 JSONL을 노트북으로 옮겨 커밋한다, ADR-017)
data "aws_iam_policy_document" "bench" {
  statement {
    sid     = "ReadRawAndLake"
    actions = ["s3:GetObject", "s3:ListBucket", "s3:GetBucketLocation"]
    resources = [
      aws_s3_bucket.raw.arn,
      "${aws_s3_bucket.raw.arn}/*",
      aws_s3_bucket.lake.arn,
      "${aws_s3_bucket.lake.arn}/*",
    ]
  }

  statement {
    sid       = "WriteBenchResults"
    actions   = ["s3:PutObject", "s3:AbortMultipartUpload"]
    resources = ["${aws_s3_bucket.lake.arn}/bench-results/*"]
  }

  statement {
    sid       = "WriteAthenaResults"
    actions   = ["s3:PutObject", "s3:AbortMultipartUpload"]
    resources = ["${aws_s3_bucket.lake.arn}/athena-results/*"]
  }

  statement {
    sid = "RunAthenaInWorkgroup"
    actions = [
      "athena:StartQueryExecution",
      "athena:GetQueryExecution",
      "athena:GetQueryResults",
      "athena:StopQueryExecution",
      "athena:GetWorkGroup",
    ]
    resources = [aws_athena_workgroup.main.arn]
  }

  statement {
    sid       = "ReadGlueCatalog"
    actions   = ["glue:GetDatabase", "glue:GetDatabases", "glue:GetTable", "glue:GetTables", "glue:GetPartitions"]
    resources = ["*"]
  }
}

resource "aws_iam_role_policy" "bench" {
  count = var.create_bench_ec2 ? 1 : 0

  name   = "bench-access"
  role   = aws_iam_role.bench[0].id
  policy = data.aws_iam_policy_document.bench.json
}

resource "aws_iam_instance_profile" "bench" {
  count = var.create_bench_ec2 ? 1 : 0

  name = "gh-archive-bench"
  role = aws_iam_role.bench[0].name
}

resource "aws_instance" "bench" {
  count = var.create_bench_ec2 ? 1 : 0

  ami                         = data.aws_ssm_parameter.al2023[0].value
  instance_type               = var.bench_instance_type
  subnet_id                   = aws_subnet.bench[0].id
  vpc_security_group_ids      = [aws_security_group.bench[0].id]
  iam_instance_profile        = aws_iam_instance_profile.bench[0].name
  associate_public_ip_address = true

  # OS에서 shutdown하면 종료(terminate)가 아니라 중지(stop)한다.
  # 중지 상태에서는 컴퓨트 요금이 없고 디스크 요금만 남는다. 디스크까지 지우려면 create_bench_ec2=false로 apply.
  instance_initiated_shutdown_behavior = "stop"

  metadata_options {
    http_tokens = "required"
  }

  # ADR-017: gp3 기본 성능. 2차에서 PG L 규모 때문에 50GB → 100GB (ADR-033 결정 8, 속도는 같다).
  # 크기를 바꾸면 bench/config/의 disk도 함께 바꾼다. 결과의 하드웨어 칸에 그대로 기록한다.
  root_block_device {
    volume_type           = "gp3"
    volume_size           = 100
    iops                  = 3000
    throughput            = 125
    encrypted             = true
    delete_on_termination = true
  }

  user_data = templatefile("${path.module}/bench_user_data.sh.tftpl", {
    auto_shutdown_minutes = var.auto_shutdown_minutes
  })
  user_data_replace_on_change = true

  tags = {
    Name = "gh-archive-bench"
  }
}
