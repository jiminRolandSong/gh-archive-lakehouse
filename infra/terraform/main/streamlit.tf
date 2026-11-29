# Streamlit 대시보드가 S3에 내보낸 파일을 읽을 때 쓰는 IAM 사용자 (ADR-026).
# Streamlit Community Cloud는 AWS 역할을 빌릴 수 없어서 장기 키가 필요하다.
# 그래서 할 수 있는 일을 lake 버킷 exports/ 아래 파일 읽기 하나로 좁힌다.
# 접근 키는 Terraform으로 만들지 않는다 (state에 비밀 키가 남는다). 사람이 CLI로 만든다:
#   aws iam create-access-key --user-name gh-archive-streamlit

resource "aws_iam_user" "streamlit" {
  name = "gh-archive-streamlit"
}

data "aws_iam_policy_document" "streamlit" {
  statement {
    sid       = "ReadExports"
    actions   = ["s3:GetObject"]
    resources = ["${aws_s3_bucket.lake.arn}/exports/*"]
  }
}

resource "aws_iam_user_policy" "streamlit" {
  name   = "read-exports"
  user   = aws_iam_user.streamlit.name
  policy = data.aws_iam_policy_document.streamlit.json
}
