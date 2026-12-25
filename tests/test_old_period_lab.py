from tools.old_period_lab import judge

GOOD = {"n": 300, "avg": .2, "early": .2, "late": .2, "trim1": .1, "cap5": .1, "cost": .1, "p": .995, "base_early": 0, "base_late": .1}


def test_judge():
    assert judge(GOOD)["pass"] == "통과"
    assert judge(GOOD | {"n": 199})["pass"] == "판단 못 함"
    assert judge(GOOD | {"n": 199, "late": -.1})["pass"] == "탈락"
    assert judge(GOOD | {"p": .98})["ok"] == "OOOOOXOO"
    assert judge(GOOD | {"avg": .09})["ok"] == "OOOOOOOX"
    assert judge(GOOD | {"late": .05})["ok"] == "OOOOOOXO"
