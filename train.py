"""
train.py  ---  遺伝的アルゴリズムで EvalAgent の重みを最適化する

考え方:
  1. 重みの組（=個体）をたくさん用意する
  2. それぞれを固定の相手と戦わせ、支配率を「点数」にする
  3. 点数の高い個体を残し、交配・突然変異させて次の世代を作る
  4. これを繰り返す

工夫している点:
  * 点数に勝率ではなく支配率を使う（勝率はブレが大きすぎて学習が運ゲーになる）
  * 同じ世代の全個体に「同じ乱数シード」を使う（共通乱数法）。
    条件を揃えることで、運の差ではなく重みの差だけが点数に出る。
  * 世代ごとにシードは変える（特定の初期配置だけに強い個体ができるのを防ぐ）

実行:
  python train.py                      # 既定の設定で学習
  python train.py --generations 40 --workers 8
"""

import argparse
import csv
import json
import os
import random
import time
from concurrent.futures import ProcessPoolExecutor

import territory as T
from arena import AgentSpec, run_game

TOTAL_CELLS = T.ROWS * T.COLS

# 点数を測る打ち切りターン数。
# 最後まで戦わせると「全滅させたか否か」の0/1になってしまい、
# 惜しかった個体と全然ダメな個体の区別がつかない。
# 途中で止めて支配率を測ると、連続した点数になって学習が進みやすい。
EVAL_TURNS = 150

# 1試合の中で支配率を測るタイミング。
# 最終結果1点だけだと運の影響が大きいので、複数時点の平均を点数にする。
SAMPLE_AT = (50, 80, 110, 140)

# ===== 学習する遺伝子と、その動ける範囲 =====
# 評価関数の "cells" 重みは 1.0 に固定する。
# 全体を2倍しても強さは変わらない（比だけが意味を持つ）ので、
# 基準を固定しないと無意味に値が膨らんで学習が進まなくなる。
GENE_BOUNDS = {
    # 前回は 11個中4個が範囲の端に張り付いた。「柵の外にもっと良い値がある」
    # というサインなので、範囲を大きく広げてある。
    # 項目ごとに値の大きさが1桁違う（兵力は数百、マス数は数十）ため、
    # 上限も項目ごとに変えている。
    "troops":      (0.0, 12.0),  # 兵力の期待値（値が大きいので上限も大きく）
    "max_group":   (0.0, 6.0),   # 最大の連結領地
    "risk":        (0.0, 6.0),   # 取られそうなマスへのペナルティ
    "waste":       (0.0, 6.0),   # 捨てられる補充へのペナルティ
    "exposure":    (0.0, 4.0),   # 国境の長さへのペナルティ
    "leader":      (0.0, 8.0),   # 突出した敵を叩く動機
    "min_prob":    (0.05, 0.70), # 検討する最低勝率
    "margin":      (-3.0, 10.0), # 攻撃しない場合に対する上乗せ要求
    "k_follow":    (0.0, 3.0),   # 取った後さらに攻めやすいかの重視度
    "k_border":    (0.0, 2.0),   # 国境が伸びないことの重視度
}

# これまでに得られた最強の重み（殿堂入り）。世代が進むたびにここへ追加していく。
GEN1_W = {"cells": 1.000, "troops": 1.635, "safe_cells": 2.338, "max_group": 1.084,
          "risk": 1.173, "waste": 1.705, "exposure": 0.764, "leader": 0.529}
GEN1 = {"weights": GEN1_W, "min_prob": 0.181, "margin": 2.404,
        "depth": 1, "top_k": 10}

GEN2_W = {"cells": 1.000, "troops": 4.000, "safe_cells": 0.000, "max_group": 2.276,
          "risk": 1.314, "waste": 1.051, "exposure": 1.000, "leader": 2.000}
GEN2 = {"weights": GEN2_W, "min_prob": 0.416, "margin": -0.164,
        "k_follow": 0.508, "k_border": 0.547, "depth": 1, "top_k": 10}

# 対戦相手（固定）。相手も一緒に進化させると目標が動いて学習が安定しないため、
# 動かない相手を基準にする。ただし弱い相手ばかりだと差が出ないので、
# 現時点の最強（GEN2）を主力に据える。
# GEN2 を depth=2 でも置いているのは、読みの深さで負けない個体を求めるため。
OPPONENTS = [
    AgentSpec("gen2-d2", "eval", dict(GEN2, depth=2)),
    AgentSpec("gen2-d1", "eval", dict(GEN2)),
    AgentSpec("gen1", "eval", dict(GEN1)),
    AgentSpec("prob-0.55", "prob", {"threshold": 0.55}),
]


# ---------- 遺伝子 <-> エージェント ----------
def random_genome(rng):
    return {k: rng.uniform(lo, hi) for k, (lo, hi) in GENE_BOUNDS.items()}


def clamp(genome):
    return {k: min(max(v, GENE_BOUNDS[k][0]), GENE_BOUNDS[k][1])
            for k, v in genome.items()}


def genome_to_spec(genome, name="candidate", top_k=10, depth=2):
    # safe_cells は前回の学習が自ら 0.0 を選んだ（exposure と役割が重複）。
    # 探索空間を狭めるため固定する。
    weights = {"cells": 1.0, "safe_cells": 0.0}
    for k in ("troops", "max_group", "risk", "waste", "exposure", "leader"):
        weights[k] = genome[k]
    return AgentSpec(name, "eval", {
        "weights": weights,
        "depth": depth,
        "top_k": top_k,
        "min_prob": genome["min_prob"],
        "margin": genome["margin"],
        "k_follow": genome["k_follow"],
        "k_border": genome["k_border"],
    })


# ---------- 点数づけ ----------
def fitness(genome, seeds, top_k=10, depth=2, max_turns=EVAL_TURNS):
    """固定の相手と戦わせ、平均支配率と勝率を返す"""
    spec = genome_to_spec(genome, top_k=top_k, depth=depth)
    share_sum = 0.0
    wins = 0
    for i, seed in enumerate(seeds):
        seat = i % T.N_PLAYERS          # 席順の有利不利を打ち消す
        seating = OPPONENTS[:]
        seating.insert(seat, spec)
        result = run_game(seating, seed=seed, max_turns=max_turns,
                          sample_at=SAMPLE_AT)
        share_sum += sum(s[seat] for s in result["samples"]) / len(SAMPLE_AT) / TOTAL_CELLS
        if result["winner"] == seat:
            wins += 1
    return share_sum / len(seeds), wins / len(seeds)


def _job(args):
    """並列実行用。トップレベル関数でないとWindowsで動かない"""
    genome, seeds, top_k, depth = args
    return fitness(genome, seeds, top_k, depth)


# ---------- 遺伝的操作 ----------
def crossover(a, b, rng):
    return {k: (a[k] if rng.random() < 0.5 else b[k]) for k in a}


def mutate(genome, rng, sigma):
    child = {}
    for k, v in genome.items():
        lo, hi = GENE_BOUNDS[k]
        child[k] = v + rng.gauss(0, sigma * (hi - lo))
    return clamp(child)


def tournament(pop, scores, rng, size=3):
    idx = max(rng.sample(range(len(pop)), size), key=lambda i: scores[i])
    return pop[idx]


# ---------- 学習本体 ----------
def save_checkpoint(path, pop, gen, best_ever, best_score, rng):
    with open(path, "w", encoding="utf-8") as f:
        json.dump({"population": pop, "generation": gen,
                   "best_genome": best_ever, "best_score": best_score,
                   "rng_state": repr(rng.getstate())}, f, ensure_ascii=False)


def train(generations=25, pop_size=12, games=10, elite=3,
          sigma_start=0.20, sigma_end=0.05, top_k=10, depth=2,
          workers=1, seed=0, outdir=".", resume=False):
    rng = random.Random(seed)
    ckpt_path = os.path.join(outdir, "checkpoint.json")
    log_path = os.path.join(outdir, "train_log.csv")
    start_gen = 0
    best_ever = None
    best_score = -1.0

    if resume and os.path.exists(ckpt_path):
        with open(ckpt_path, encoding="utf-8") as f:
            ck = json.load(f)
        pop = ck["population"]
        start_gen = ck["generation"]
        best_ever = ck["best_genome"]
        best_score = ck["best_score"]
        rng.setstate(eval(ck["rng_state"]))
        pop_size = len(pop)
        print(f"第{start_gen}世代から再開します（これまでの最高 {best_score * 100:.1f}%）")
    else:
        pop = [random_genome(rng) for _ in range(pop_size)]
        with open(log_path, "w", newline="", encoding="utf-8") as f:
            csv.writer(f).writerow(["generation", "best_share", "best_winrate",
                                    "mean_share", "seconds"])
    history = []

    pool = ProcessPoolExecutor(max_workers=workers) if workers > 1 else None
    try:
        for gen in range(start_gen, generations):
            t0 = time.time()
            # 同じ世代は全員同じシードで戦う（共通乱数法）
            seeds = [rng.randrange(10 ** 9) for _ in range(games)]
            args = [(g, seeds, top_k, depth) for g in pop]

            if pool:
                results = list(pool.map(_job, args))
            else:
                results = [_job(a) for a in args]

            shares = [r[0] for r in results]
            winrates = [r[1] for r in results]

            order = sorted(range(pop_size), key=lambda i: -shares[i])
            gen_best = order[0]
            if shares[gen_best] > best_score:
                best_score = shares[gen_best]
                best_ever = dict(pop[gen_best])
                with open(os.path.join(outdir, "best_weights.json"), "w",
                          encoding="utf-8") as f:
                    json.dump({"genome": best_ever, "share": best_score,
                               "generation": gen}, f, ensure_ascii=False, indent=2)

            elapsed = time.time() - t0
            mean_share = sum(shares) / pop_size
            print(f"第{gen + 1:>3}世代  最高支配率 {shares[gen_best] * 100:5.1f}%  "
                  f"(勝率 {winrates[gen_best] * 100:5.1f}%)  "
                  f"平均 {mean_share * 100:5.1f}%  {elapsed:5.1f}秒")
            history.append(shares[gen_best])
            with open(log_path, "a", newline="", encoding="utf-8") as f:
                csv.writer(f).writerow([gen + 1, shares[gen_best],
                                        winrates[gen_best], mean_share, elapsed])

            # --- 次の世代を作る ---
            sigma = sigma_start + (sigma_end - sigma_start) * gen / max(1, generations - 1)
            new_pop = [dict(pop[i]) for i in order[:elite]]     # 優秀な個体はそのまま残す
            while len(new_pop) < pop_size:
                pa = tournament(pop, shares, rng)
                pb = tournament(pop, shares, rng)
                new_pop.append(mutate(crossover(pa, pb, rng), rng, sigma))
            pop = new_pop
            save_checkpoint(ckpt_path, pop, gen + 1, best_ever, best_score, rng)
    finally:
        if pool:
            pool.shutdown()

    print("\n=== 学習結果（最良の重み）===")
    for k, v in best_ever.items():
        print(f"  {k:<12}{v:8.3f}")
    print(f"  支配率 {best_score * 100:.1f}%")
    print(f"\n{os.path.join(outdir, 'best_weights.json')} に保存しました")
    return best_ever, best_score


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--generations", type=int, default=25)
    ap.add_argument("--pop", type=int, default=12)
    ap.add_argument("--games", type=int, default=10, help="1個体あたりの試合数")
    ap.add_argument("--workers", type=int, default=1, help="並列数。CPUコア数まで")
    ap.add_argument("--top-k", type=int, default=10)
    ap.add_argument("--depth", type=int, default=2)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--resume", action="store_true", help="前回の続きから学習")
    args = ap.parse_args()
    train(generations=args.generations, pop_size=args.pop, games=args.games,
          workers=args.workers, top_k=args.top_k, depth=args.depth,
          seed=args.seed, resume=args.resume)


if __name__ == "__main__":
    main()