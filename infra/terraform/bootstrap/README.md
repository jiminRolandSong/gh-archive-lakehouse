# Terraform state 버킷 (ADR-020)

`infra/terraform/main/`이 상태 파일을 저장할 S3 버킷을 **한 번만** 만든다.
버킷을 만드는 곳이 그 버킷에 state를 둘 수는 없어서, 이 폴더만 로컬 state를 쓴다.

## 만드는 것

| 리소스 | 설정 | 비용 |
|---|---|---|
| S3 버킷 `gh-archive-tfstate-<계정 ID>` | 버전 관리, SSE-S3(AES256), 공개 차단, ACL 끔, HTTPS만 허용, 이전 버전 90일 뒤 삭제, `prevent_destroy` | 수 KB라 사실상 0 |

잠금은 별도 DynamoDB 테이블 없이 S3 네이티브 잠금(`use_lockfile = true`, Terraform 1.10+)으로 한다. 잠금 파일(`.tflock`)도 이 버킷에 생긴다.

## 사용법 (사람이 실행, PowerShell, 저장소 루트)

```powershell
terraform "-chdir=infra/terraform/bootstrap" init
terraform "-chdir=infra/terraform/bootstrap" fmt -check
terraform "-chdir=infra/terraform/bootstrap" validate
terraform "-chdir=infra/terraform/bootstrap" plan     # 7개 추가, 변경·삭제 0개인지 확인
terraform "-chdir=infra/terraform/bootstrap" apply
terraform "-chdir=infra/terraform/bootstrap" output state_bucket_name
```

## 주의

- `terraform.tfstate`(로컬)는 gitignore 대상이다. 잃어버려도 버킷은 그대로지만, 이 폴더에서 다시 관리하려면 `terraform import`가 필요하다.
- `prevent_destroy` 때문에 `destroy`는 실패한다. 프로젝트를 정리할 때(7단계)만 코드에서 이 줄을 지우고 실행한다. 버전 관리가 켜져 있어 이전 버전까지 비워야 버킷이 지워진다.
- 버킷 이름에는 계정 ID가 들어간다. `main/`의 backend 설정에는 `backend.hcl`(gitignore)로 넘긴다 (PR 2).
