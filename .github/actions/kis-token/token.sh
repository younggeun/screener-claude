#!/usr/bin/env bash
# token.sh open|seal 암호문 토큰폴더   (비밀값은 환경변수로만 받고, 토큰은 출력하지 않는다)
set -euo pipefail
mode=$1 enc=$2 dir=$3 min=$((3 * 3600))
[ -n "${KIS_APP_SECRET:-}" ] || { echo "[토큰] 시크릿 없음 → 건너뜀"; exit 0; }
crypt() { openssl enc -aes-256-cbc -pbkdf2 -iter 200000 -md sha256 -pass env:KIS_APP_SECRET "$@"; }
umask 077
if [ "$mode" = open ]; then
  [ -f "$enc" ] || { echo "[토큰] 이어 쓸 토큰 없음 → 필요할 때 새로 발급"; exit 0; }
  mkdir -p "$dir"
  tmp=$(mktemp); trap 'rm -f "$tmp"' EXIT
  crypt -d -in "$enc" -out "$tmp" 2>/dev/null || { echo "[토큰] 풀 수 없음 → 새로 발급"; exit 0; }
  left=$(jq -r '(.token.expires_at - now) | floor' "$tmp" 2>/dev/null) || { echo "[토큰] 풀 수 없음 → 새로 발급"; exit 0; }
  name=$(jq -r .name "$tmp")
  [[ "$name" =~ ^token-(prod|paper)-[0-9a-f]{12}\.json$ ]] || { echo "[토큰] 이름이 다름 → 새로 발급"; exit 0; }
  [ "$left" -gt "$min" ] || { echo "[토큰] 곧 끝나는 토큰 → 새로 발급"; exit 0; }
  jq -c .token "$tmp" > "$dir/$name"
  sha256sum "$dir/$name" | cut -d' ' -f1 > "$dir/.opened"
  echo "[토큰] 이어 씀 (남은 시간 $((left / 3600))시간)"
else
  f=$(ls "$dir"/token-prod-*.json 2>/dev/null | head -1 || true)
  [ -n "$f" ] || { echo "[토큰] 저장할 토큰 없음"; exit 0; }
  if [ "$(sha256sum "$f" | cut -d' ' -f1)" = "$(cat "$dir/.opened" 2>/dev/null)" ]; then echo "[토큰] 이어 쓴 그대로 → 저장 안 함"; exit 0; fi
  jq -c --arg n "$(basename "$f")" '{name: $n, token: .}' "$f" | crypt -salt -out "$enc"
  echo "save=true" >> "${GITHUB_OUTPUT:-/dev/null}"
  echo "[토큰] 새로 발급한 토큰을 암호화해 저장"
fi
