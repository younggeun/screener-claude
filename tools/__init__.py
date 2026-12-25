"""연구 도구. lab/ 폴더(고정해 둔 종목 목록·지수, .github/actions/lab-data 가 풀어 줌)가 있으면 그것만 쓰고 새로 받지 않는다."""
from pathlib import Path

if Path("lab/universe.csv").exists():
    from . import frozen
    frozen.install(Path("lab"))
