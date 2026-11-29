#!/bin/bash
# NAT 인스턴스 첫 부팅 설정 (pipeline_network.tf). Amazon Linux 2023.
# AWS 문서의 "NAT 인스턴스 만들기" 절차와 같다: 패킷 전달을 켜고, 나가는 패킷의 출발지를
# 이 인스턴스 주소로 바꾼다(MASQUERADE). 설정은 저장해서 재부팅·자동 복구 뒤에도 유지된다.
set -euo pipefail

# t4g.nano는 메모리가 512MB라 dnf가 패키지 목록을 받다가 메모리 부족으로 죽는다
# (2026-11-29 첫 배포에서 확인: "Out of memory: Killed process (dnf)"). 스왑 1GB를 먼저 만든다.
if [ ! -f /swapfile ]; then
  dd if=/dev/zero of=/swapfile bs=1M count=1024
  chmod 600 /swapfile
  mkswap /swapfile
  echo "/swapfile swap swap defaults 0 0" >> /etc/fstab
fi
swapon /swapfile || true

# 부팅 직후 네트워크가 늦게 올라올 수 있어 몇 번 다시 시도한다. 끝내 실패하면 멈춘다.
installed=false
for attempt in 1 2 3 4 5; do
  if dnf install -y iptables-services; then
    installed=true
    break
  fi
  echo "dnf install failed (attempt ${attempt}), retrying" >&2
  sleep 10
done
if [ "$installed" != true ]; then
  echo "iptables-services install failed after 5 attempts" >&2
  exit 1
fi

systemctl enable --now iptables

echo "net.ipv4.ip_forward = 1" > /etc/sysctl.d/90-nat.conf
sysctl -p /etc/sysctl.d/90-nat.conf

# 기본 경로가 나가는 네트워크 카드 이름 (보통 ens5)
iface="$(ip route show default | awk '{print $5; exit}')"

iptables -t nat -A POSTROUTING -o "$iface" -s 10.40.0.0/16 -j MASQUERADE
# iptables-services 기본 규칙의 "FORWARD 거부"를 지운다 (보안 그룹이 VPC 안에서 오는 것만 받는다)
iptables -F FORWARD
service iptables save
echo "NAT setup complete"
