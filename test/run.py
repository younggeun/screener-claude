"""시험: 새 수급 한 장(kis/marketnow.py)을 진짜 한투로. 조회만."""
import json, socket, sys, time
from kis import client as k, marketnow
try: socket.create_connection(("openapi.koreainvestment.com", 9443), 8).close()
except OSError: print("## 한투 접속 안 됨"); sys.exit(1)
c = k.get_client(); t = time.time(); r = marketnow.snap(c)
print("##", c.calls, "번", round(time.time() - t, 1), "초", json.dumps(r, ensure_ascii=False))
