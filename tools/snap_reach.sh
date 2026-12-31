#!/usr/bin/env bash
# 종가 저장(close-snap.yml)용: 한투에 1분 동안 접속이 안 되면 이 실행을 끝내고 다른 컴퓨터에서 다시 시작시킨다 (최대 3번).
# 15:59 가 넘으면 종가는 저장하지 않지만(screener/regular.py) 지난 날 일봉 맞추기는 해 두면 저녁 스캔이 빨라지므로 시각은 보지 않는다.
# SWAP = 지금까지 바꾼 횟수. 저녁 스캔용은 scan_reach.sh
set -u
python -m kis.reach --limit "${LIMIT:-60}" && exit 0
n=$(( ${SWAP:-0} + 1 ))
if [ "$n" -gt 3 ]; then echo "::error::컴퓨터를 세 번 바꿔도 한투에 접속이 안 됨"; exit 1; fi
gh workflow run close-snap.yml --repo "$GITHUB_REPOSITORY" --ref "$GITHUB_REF_NAME" -f "swap=$n" \
  && echo "::warning::한투에 접속이 안 되는 컴퓨터 → 다른 컴퓨터에서 다시 시작 ($n/3)"
exit 1
