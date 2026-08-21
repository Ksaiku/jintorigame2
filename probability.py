"""
probability.py  ---  「兵士a個 vs 兵士d個」で攻撃側が勝つ確率を厳密に計算する

サイコロはn個振って合計を比べる。同数は攻撃側の負け。
毎回シミュレーションすると遅いので、起動時に1回だけ表を作って使い回す。
"""

from territory import MAX_SOLDIERS


def sum_distribution(n):
    """6面ダイスをn個振ったときの「合計 -> 確率」を返す"""
    dist = {0: 1.0}
    for _ in range(n):
        nxt = {}
        for total, prob in dist.items():
            for pip in range(1, 7):
                nxt[total + pip] = nxt.get(total + pip, 0.0) + prob / 6
        dist = nxt
    return dist


def _build_table():
    dists = {n: sum_distribution(n) for n in range(1, MAX_SOLDIERS + 1)}
    table = {}
    for a in range(1, MAX_SOLDIERS + 1):
        for d in range(1, MAX_SOLDIERS + 1):
            p = 0.0
            for atk_sum, pa in dists[a].items():
                for def_sum, pd in dists[d].items():
                    if atk_sum > def_sum:      # 同数は攻撃側の負け
                        p += pa * pd
            table[(a, d)] = p
    return table


WIN_PROB = _build_table()


def win_prob(atk, dfn):
    return WIN_PROB[(atk, dfn)]


if __name__ == "__main__":
    print("     " + "".join(f"守{d:>7}" for d in range(1, MAX_SOLDIERS + 1)))
    for a in range(1, MAX_SOLDIERS + 1):
        row = "".join(f"{WIN_PROB[(a, d)] * 100:>7.1f}" for d in range(1, MAX_SOLDIERS + 1))
        print(f"攻{a} " + row)