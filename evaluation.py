"""
evaluation.py  ---  「この盤面は自分にとってどのくらい良いか」を点数にする

方針（人間の思考ロジックをそのまま式にしたもの）:
  1. ターン終了時の兵力補充を見込む（8のマスには入らないので、空きマスに分配）
  2. 補充後の自陣に、隣接する敵が攻めてきたときの「取られる確率」を出す
  3. その結果、次の自分のターン開始時に残っているマス数・兵力の期待値を求める
  4. 加えて「敵に接していない安全なマス」「最大の連結領地」も加点する

重みを変えると性格が変わる。この重みが、後の機械学習で最適化する対象になる。
"""

from territory import MAX_SOLDIERS, N_PLAYERS, NEIGHBORS
from probability import WIN_PROB

# 脅威の見積もり方。"product" = 隣接する敵全員から1回ずつ攻められる前提、
# "max" = 最も強い1体だけを見る。arena.py でどちらが強いか比較できる。
THREAT_MODEL = "max"

# 重みの初期値（すべて後で学習させる）
DEFAULT_WEIGHTS = {
    "cells":       1.00,  # 次ターンに残っている自陣マス数の期待値
    "troops":      0.30,  # 次ターンに残っている兵力の期待値
    "safe_cells":  0.40,  # 敵に接していないマス（絶対に取られない）
    "max_group":   0.15,  # 最大の連結領地の大きさ
    "risk":        0.00,  # 取られる期待マス数への追加ペナルティ
    # --- 以下は追加項目（すべて減点方向） ---
    "waste":       0.20,  # 上限8で捨てられる補充の量。攻めて受け皿を作ると減る
    "exposure":    0.05,  # 国境の長さ（自陣に隣接する敵マスの延べ数）
    "leader":      0.20,  # 最大勢力の敵の大きさ。突出した相手を叩く動機になる
}


def win_prob_f(atk, dfn):
    """勝率表を小数の兵力にも使えるようにした版（表の値を線形補間）"""
    a = min(max(atk, 1.0), float(MAX_SOLDIERS))
    d = min(max(dfn, 1.0), float(MAX_SOLDIERS))
    a0 = int(a); a1 = min(a0 + 1, MAX_SOLDIERS); fa = a - a0
    d0 = int(d); d1 = min(d0 + 1, MAX_SOLDIERS); fd = d - d0
    return ((1 - fa) * (1 - fd) * WIN_PROB[(a0, d0)]
            + fa * (1 - fd) * WIN_PROB[(a1, d0)]
            + (1 - fa) * fd * WIN_PROB[(a0, d1)]
            + fa * fd * WIN_PROB[(a1, d1)])


def reinforced_strength(game, player):
    """
    ターン終了時の補充を受けた後の、自分の各マスの兵力を試算する。

    補充量は自分のマス数。上限8で溢れた分は他のマスに回るので、
    「水を注いで、満杯になった容器を除いてまた注ぐ」を繰り返して配る。
      例) 26マス（8が6・7が6・1が14）なら、
          まず20マスに26/20ずつ注ぐと7のマスが満杯になり6人ぶん消費、
          残り20人を14マスで分けて 1 + 20/14 = 2.43 になる。
    """
    cells = game._cells[player]
    after = {c: float(game.soldiers[c[0]][c[1]]) for c in cells}
    remaining = float(len(cells))
    open_cells = [c for c in cells if after[c] < MAX_SOLDIERS]

    while remaining > 1e-9 and open_cells:
        share = remaining / len(open_cells)
        overflow = [c for c in open_cells if after[c] + share >= MAX_SOLDIERS]
        if not overflow:                      # 誰も溢れないので配って終わり
            for c in open_cells:
                after[c] += share
            remaining = 0.0
        else:                                 # 満杯になるマスを埋めて、残りを再分配
            for c in overflow:
                remaining -= (MAX_SOLDIERS - after[c])
                after[c] = float(MAX_SOLDIERS)
            open_cells = [c for c in open_cells if after[c] < MAX_SOLDIERS]
    return after


def largest_group(game, player):
    """自陣のうち、いちばん大きな「つながった塊」の大きさ"""
    cells = game._cells[player]
    seen = set()
    best = 0
    for start in cells:
        if start in seen:
            continue
        stack = [start]
        seen.add(start)
        size = 0
        while stack:
            r, c = stack.pop()
            size += 1
            for nb in NEIGHBORS[r][c]:
                if nb in cells and nb not in seen:
                    seen.add(nb)
                    stack.append(nb)
        best = max(best, size)
    return best


def evaluate(game, player, weights=DEFAULT_WEIGHTS):
    """次の自分のターン開始時点を見越した盤面の点数"""
    cells = game._cells[player]
    if not cells:
        return -1000.0

    # 自分は「攻撃 → 補充」の後に敵の番が来るので補充後の値。
    # 敵は自分の番が来る前に攻めてくるので、補充前の現在値のまま。
    after = reinforced_strength(game, player)
    owner = game.owner
    soldiers = game.soldiers

    exp_cells = 0.0     # 生き残るマス数の期待値
    exp_troops = 0.0    # 生き残る兵力の期待値
    lost_cells = 0.0
    safe_cells = 0
    capacity = 0.0      # あと何人受け入れられるか（上限8まで）
    exposure = 0        # 国境の長さ

    for (r, c) in cells:
        my = after[(r, c)]
        capacity += MAX_SOLDIERS - game.soldiers[r][c]
        n_enemy = 0
        if THREAT_MODEL == "max":
            # 最も兵力の多い隣接敵からの1回だけを脅威とみなす
            worst = 0
            for nb in NEIGHBORS[r][c]:
                if owner[nb[0]][nb[1]] == player:
                    continue
                n_enemy += 1
                worst = max(worst, soldiers[nb[0]][nb[1]])
            survive = 1.0 - win_prob_f(worst, my) if n_enemy else 1.0
        else:
            # 隣接する敵が全員1回ずつ攻めてきて、その全部を凌ぐ確率
            survive = 1.0
            for nb in NEIGHBORS[r][c]:
                if owner[nb[0]][nb[1]] == player:
                    continue
                n_enemy += 1
                survive *= (1.0 - win_prob_f(soldiers[nb[0]][nb[1]], my))
        if n_enemy == 0:
            safe_cells += 1
        exposure += n_enemy
        exp_cells += survive
        exp_troops += my * survive
        lost_cells += (1.0 - survive)

    # 補充量は自分のマス数。受け皿を超えた分は捨てられる
    waste = max(0.0, len(cells) - capacity)

    # 突出している敵の大きさ（最大勢力）
    leader = 0
    for q in range(N_PLAYERS):
        if q != player and game._cells[q]:
            leader = max(leader, len(game._cells[q]))

    w = weights
    return (w.get("cells", 0.0) * exp_cells
            + w.get("troops", 0.0) * exp_troops
            + w.get("safe_cells", 0.0) * safe_cells
            + w.get("max_group", 0.0) * largest_group(game, player)
            - w.get("risk", 0.0) * lost_cells
            - w.get("waste", 0.0) * waste
            - w.get("exposure", 0.0) * exposure
            - w.get("leader", 0.0) * leader)