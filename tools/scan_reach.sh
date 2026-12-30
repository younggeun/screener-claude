#!/usr/bin/env bash
# 한투에 3분 동안 접속이 안 되면 이 실행을 끝내고 다른 컴퓨터에서 스캔을 다시 시작시킨다 (최대 2번). scan.yml 이 부른다.
# SWAP = 지금까지 바꾼 횟수, AUTO/FORCE/FRESH = 원래 실행의 입력 (예약 실행이면 비어 있음)
set -u
python -m kis.reach --limit "${LIMIT:-180}" && exit 0
n=$(( ${SWAP:-0} + 1 ))
if [ "$n" -gt 2 ]; then echo "::error::컴퓨터를 두 번 바꿔도 한투에 접속이 안 됨"; exit 1; fi
if gh workflow run scan.yml --repo "$GITHUB_REPOSITORY" --ref "$GITHUB_REF_NAME" \
    -f "auto=${AUTO:-true}" -f "force=${FORCE:-false}" -f "fresh=${FRESH:-false}" -f "swap=$n"; then
  echo "swapped=true" >> "$GITHUB_OUTPUT"
  echo "::warning::한투에 접속이 안 되는 컴퓨터 → 다른 컴퓨터에서 다시 시작 ($n/2)"
fi
exit 1
