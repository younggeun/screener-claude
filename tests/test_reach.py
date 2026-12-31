"""한투 접속 확인: 되면 바로, 잠깐 끊긴 것은 기다리고, 안 되면 정한 시간 안에 컴퓨터를 바꾼다."""
import os
import subprocess
from pathlib import Path

import requests

from kis import reach as R

ROOT = Path(__file__).resolve().parent.parent


def play(ok_at):
    """ok_at 초부터 접속되는 서버. 접속 실패는 TRY 초를 쓴다. → (결과, 걸린 초)"""
    t = [0.0]

    def get(url, **k):
        if t[0] < ok_at:
            t[0] += R.TRY
            raise requests.ConnectTimeout()

    def sleep(s):
        t[0] += s
    return R.reach("https://x", 180, get, lambda: t[0], sleep), t[0]


def test_waits_out_a_short_cut_but_gives_up_within_three_minutes():
    assert play(0) == (True, 0)
    ok, t = play(100)
    assert ok and t <= 120
    ok, t = play(1e9)
    assert not ok and 150 <= t <= 190


def shell(tmp_path, reach_ok, script="scan_reach.sh", **env):
    b = tmp_path / "bin"
    b.mkdir(exist_ok=True)
    (b / "python").write_text(f"#!/bin/sh\nexit {0 if reach_ok else 1}\n")
    (b / "gh").write_text(f'#!/bin/sh\necho "$@" >> {tmp_path}/gh.log\n')
    for x in b.iterdir():
        x.chmod(0o755)
    out, log = tmp_path / "out", tmp_path / "gh.log"
    out.write_text("")
    log.unlink(missing_ok=True)
    p = subprocess.run(["bash", str(ROOT / "tools" / script)], capture_output=True, text=True, env={
        "PATH": f"{b}:{os.environ['PATH']}", "GITHUB_OUTPUT": str(out), "GITHUB_REPOSITORY": "a/b", "GITHUB_REF_NAME": "main", **env})
    return p.returncode, log.read_text() if log.exists() else "", out.read_text()


def test_restarts_at_most_twice_and_keeps_inputs(tmp_path):
    assert shell(tmp_path, True) == (0, "", "")
    code, gh, out = shell(tmp_path, False, SWAP="", AUTO="", FORCE="", FRESH="")            # 예약 실행: 입력이 비어 있음
    assert code == 1 and "swapped=true" in out and "auto=true" in gh and "force=false" in gh and "swap=1" in gh
    code, gh, _ = shell(tmp_path, False, SWAP="1", AUTO="false", FORCE="false", FRESH="true")
    assert "auto=false" in gh and "fresh=true" in gh and "swap=2" in gh
    assert shell(tmp_path, False, SWAP="2") == (1, "", "")


def test_close_save_restarts_at_most_three_times(tmp_path):
    go = lambda ok, n: shell(tmp_path, ok, "snap_reach.sh", SWAP=n)[:2]  # noqa: E731
    assert go(True, "0") == (0, "")
    code, gh = go(False, "")
    assert code == 1 and "close-snap.yml" in gh and "swap=1" in gh
    assert "swap=3" in go(False, "2")[1]
    assert go(False, "3") == (1, "")


def test_close_save_skips_the_rest_when_it_moves():
    """접속이 안 돼 옮긴 컴퓨터에서는 실패해도 도는 뒤 단계가 돌면 안 된다."""
    rest = (ROOT / ".github/workflows/close-snap.yml").read_text().split("tools/snap_reach.sh\n")[-1]
    ifs = [x for x in rest.splitlines() if "if:" in x and ("cancelled()" in x or "always()" in x)]
    assert len(ifs) == 4
    assert all("steps.reach.outcome == 'success'" in x or "steps.past.outcome == 'success'" in x for x in ifs)
