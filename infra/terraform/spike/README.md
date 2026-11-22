# 스파이크용 임시 Terraform (ADR-018)

1단계 스파이크에서 AWS가 필요한 항목을 확인하기 위한 최소 리소스다. **확인이 끝나면 destroy하고 이 폴더는 지운다.**
기존 운영 리소스(raw 버킷, Lambda, EventBridge)는 만들거나 바꾸지 않는다. raw 버킷은 읽기 권한만 참조한다.

## 만드는 것

| 리소스 | 용도 | 비용 |
|---|---|---|
| S3 버킷 `gh-archive-spike-<계정 ID>` | Athena 결과, 스파이크용 Iceberg 테이블 | 거의 0 |
| Glue DB `gh_archive_spike` | 스파이크 테이블 카탈로그 | 0 |
| Athena workgroup `gh-archive-spike` | 쿼리당 스캔 상한 10GB, 결과 재사용 없음 | 쿼리당 스캔 TB × $5 |
| AWS Budgets 월 20달러 알림 (`budget_email`을 넣었을 때만) | 비용 사고 감지 | 0 |
| 측정용 EC2 m7i.xlarge + gp3 50GB (`create_ec2 = true`일 때만) | #10 PG 적재, #11 콜드 상태 | 켜 둔 시간 × $0.2016 + 디스크 |
| 전용 VPC, 공용 서브넷, 인터넷 게이트웨이, 라우팅 테이블 (`create_ec2 = true`일 때만) | 계정에 기본 VPC가 없어서 EC2용으로 만든다. NAT 없음 | 0 |

EC2는 SSM Session Manager로 접속한다. SSH 키와 인바운드 포트가 없다. 부팅 후 3시간이 지나면 자동으로 중지된다.

## 사용법 (사람이 실행)

```bash
cd infra/terraform/spike
cp terraform.tfvars.example terraform.tfvars   # raw_bucket_name, budget_email 채우기
terraform init
terraform validate
terraform plan

# 1) AWS 항목만 (EC2 없이)
terraform apply

# 2) EC2 스파이크를 할 때만
terraform apply -var create_ec2=true
aws ssm start-session --region us-east-1 --target <bench_instance_id>

# EC2만 내리기 (버킷·workgroup은 유지)
terraform apply -var create_ec2=false

# 스파이크 종료: 전부 삭제
terraform destroy
```

- `terraform.tfstate`는 이 폴더에만 있다. destroy 전에 지우면 리소스를 Terraform으로 지울 수 없게 된다.
- `terraform.tfvars`, `*.tfstate*`, `.terraform/`은 git에 올리지 않는다 (루트 `.gitignore`).
