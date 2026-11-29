# GitHub Actions가 액세스 키 없이 AWS에 접근하는 방법 (CLAUDE.md §6, ADR-020).
# 워크플로가 실행될 때 GitHub가 서명한 토큰을 받아 이 역할을 1시간짜리 임시 자격으로 빌린다.
# 역할은 terraform plan에 필요한 읽기 권한만 갖는다. apply는 사람이 노트북에서 한다.
# CI는 plan을 -lock=false로 돌려 state 버킷에 아무것도 쓰지 않는다 (ADR-020 §5).

# GitHub를 토큰 발급처로 등록한다. 계정에 하나만 있을 수 있다 (2026-11-28 확인: 없었음).
# 서명 확인은 AWS가 GitHub의 신뢰 체인으로 하므로 thumbprint는 넣지 않는다.
resource "aws_iam_openid_connect_provider" "github" {
  url            = "https://token.actions.githubusercontent.com"
  client_id_list = ["sts.amazonaws.com"]
}

# 이 저장소의 main 브랜치 push와 PR에서만 역할을 빌릴 수 있다.
# 토큰의 sub 예: repo:jiminRolandSong@124591008/gh-archive-lakehouse@1467174701:pull_request
# 포크에서 온 PR은 GitHub가 토큰을 주지 않는다.
data "aws_iam_policy_document" "ci_assume" {
  statement {
    actions = ["sts:AssumeRoleWithWebIdentity"]

    principals {
      type        = "Federated"
      identifiers = [aws_iam_openid_connect_provider.github.arn]
    }

    condition {
      test     = "StringEquals"
      variable = "token.actions.githubusercontent.com:aud"
      values   = ["sts.amazonaws.com"]
    }

    condition {
      test     = "StringEquals"
      variable = "token.actions.githubusercontent.com:sub"
      values = [
        "repo:${var.github_oidc_repo}:ref:refs/heads/main",
        "repo:${var.github_oidc_repo}:pull_request",
      ]
    }
  }
}

resource "aws_iam_role" "ci" {
  name                 = "gh-archive-ci"
  assume_role_policy   = data.aws_iam_policy_document.ci_assume.json
  max_session_duration = 3600
}

locals {
  # state 버킷은 bootstrap/이 만든다. 여기서는 이름만 같은 규칙으로 만든다.
  tfstate_bucket_arn = "arn:aws:s3:::gh-archive-tfstate-${local.account_id}"
}

# terraform plan이 state와 실제 리소스를 읽는 데 필요한 것만 준다.
# 리소스를 새로 추가하면 여기에 읽기 권한도 추가해야 CI plan이 통과한다.
data "aws_iam_policy_document" "ci" {
  # state 읽기 (쓰기 없음)
  statement {
    sid       = "ReadState"
    actions   = ["s3:GetObject"]
    resources = ["${local.tfstate_bucket_arn}/main/terraform.tfstate"]
  }

  statement {
    sid       = "ListStateBucket"
    actions   = ["s3:ListBucket"]
    resources = [local.tfstate_bucket_arn]
  }

  # raw·lake 버킷 설정 읽기. 객체(데이터)는 읽지 않는다.
  statement {
    sid = "ReadBucketConfig"
    actions = [
      "s3:ListBucket",
      "s3:GetBucket*",
      "s3:GetAccelerateConfiguration",
      "s3:GetEncryptionConfiguration",
      "s3:GetLifecycleConfiguration",
      "s3:GetReplicationConfiguration",
    ]
    resources = [aws_s3_bucket.raw.arn, aws_s3_bucket.lake.arn, aws_s3_bucket.mwaa.arn]
  }

  statement {
    sid = "ReadCatalogAndQueryConfig"
    actions = [
      "glue:GetDatabase",
      "glue:GetTable",
      "glue:GetTags",
      "athena:GetWorkGroup",
      "athena:ListTagsForResource",
      "budgets:ViewBudget",
      "budgets:ListTagsForResource",
      "scheduler:GetSchedule",
    ]
    resources = ["*"]
  }

  # 이 파일의 OIDC 발급처·역할, 그리고 측정용 EC2 역할(켜져 있을 때) 읽기
  statement {
    sid = "ReadIam"
    actions = [
      "iam:GetOpenIDConnectProvider",
      "iam:GetRole",
      "iam:GetRolePolicy",
      "iam:ListRolePolicies",
      "iam:ListAttachedRolePolicies",
      "iam:GetInstanceProfile",
      # Streamlit 읽기 전용 사용자 (streamlit.tf)
      "iam:GetUser",
      "iam:GetUserPolicy",
      "iam:ListUserPolicies",
      "iam:ListAttachedUserPolicies",
      "iam:ListUserTags",
    ]
    resources = ["*"]
  }

  # 수집 Lambda (ingest_lambda.tf). 새 함수만 읽는다: 함수 정보에는 환경 변수가 들어 있어서,
  # v1 Lambda(Snowflake 비밀번호가 든 환경 변수)까지 읽게 하지 않으려고 ARN을 좁힌다.
  statement {
    sid = "ReadIngestLambda"
    actions = [
      "lambda:GetFunction",
      "lambda:GetFunctionCodeSigningConfig",
      "lambda:GetFunctionEventInvokeConfig",
      "lambda:ListVersionsByFunction",
      "lambda:ListTags",
    ]
    resources = [
      "arn:aws:lambda:${var.region}:${local.account_id}:function:${local.ingest_function_name}",
      "arn:aws:lambda:${var.region}:${local.account_id}:function:${local.ingest_function_name}:*",
    ]
  }

  # 수집 Lambda의 로그 그룹, 실패 알람, 알림 주제
  statement {
    sid = "ReadIngestMonitoring"
    actions = [
      "logs:DescribeLogGroups",
      "logs:ListTagsForResource",
      "logs:ListTagsLogGroup",
      "cloudwatch:DescribeAlarms",
      "cloudwatch:ListTagsForResource",
      "sns:GetTopicAttributes",
      "sns:GetSubscriptionAttributes",
      "sns:ListTagsForResource",
    ]
    resources = ["*"]
  }

  # 매일 작업 워크플로 (pipeline_workflow.tf): 코드 버킷의 정의 YAML·코드 zip 정보,
  # 워크플로 CloudFormation 스택, 실행 결과 이벤트 규칙, 대시보드
  statement {
    sid = "ReadDailyWorkflow"
    actions = [
      "s3:GetObject",
      "s3:GetObjectVersion",
      "s3:GetObjectTagging",
      "s3:GetObjectAcl",
    ]
    resources = ["${aws_s3_bucket.mwaa.arn}/*"]
  }

  statement {
    sid = "ReadDailyMonitoring"
    actions = [
      "cloudformation:DescribeStacks",
      "cloudformation:GetTemplate",
      "events:DescribeRule",
      "events:ListTargetsByRule",
      "events:ListTagsForResource",
      "cloudwatch:GetDashboard",
      "logs:DescribeResourcePolicies",
    ]
    resources = ["*"]
  }

  # 측정용 EC2가 켜져 있을 때 plan이 읽는 것
  statement {
    sid = "ReadBenchEc2"
    actions = [
      "ec2:Describe*",
      "ssm:GetParameter",
    ]
    resources = ["*"]
  }
}

resource "aws_iam_role_policy" "ci" {
  name   = "terraform-plan-read"
  role   = aws_iam_role.ci.id
  policy = data.aws_iam_policy_document.ci.json
}
