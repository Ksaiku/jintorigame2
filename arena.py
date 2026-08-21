"""
arena.py  ---  CPU同士を大量に戦わせて強さを測る「実験場」

画面を一切出さずに戦わせるので高速。
後の学習フェーズ（遺伝的アルゴリズム等）は、このファイルの
play_match() を「点数をつける関数」として呼び出す形になる。

実行:  python arena.py
"""

import math
import random
import time
from dataclasses import dataclass, field

import territory as T
from agents import ProbAgent, GreedyAgent, RandomAgent, EvalAgent

MAX_TURNS = 400    # これを超えたら打ち切り（無限ループ防止）


@dataclass
class AgentSpec:
    """
    「どんなCPFを作るか」のレシピ。
    エージェントの実体ではなく設定だけを持つので、コピーや保存がしやすい。
    後で並列処理や学習をするときに、この形が効いてくる。
    """
    name: str
    kind: str = "prob"
    params: dict = field(default_factory=dict)

    def build(self, rng):
        if self.kind == "eval":
            return EvalAgent(rng=rng, **self.params)
        if self.kind == "prob":
            return ProbAgent(rng=rng, **self.params)
        if self.kind == "greedy":
            return GreedyAgent(rng=rng, **self.params)
        if self.kind == "random":
            return RandomAgent(rng=rng, **self.params)
        raise ValueError(f"未知のkind: {self.kind}")


def run_game(specs, seed=None, max_turns=MAX_TURNS, sample_at=None):
    """
    1試合を最後まで進める。
    specs[p] が席pのCPU。戻り値は結果の辞書。

    sample_at に [60, 100, 150] のようにターン数を渡すと、その時点の
    マス数も記録して返す。1試合から複数回測ることで、
    最終結果1点だけで評価するより測定誤差を小さくできる。
    """
    game = T.Game(seed=seed)
    agents = [spec.build(game.rng) for spec in specs]
    samples = []
    next_i = 0

    while not game.is_over() and game.turn_count < max_turns:
        if sample_at and next_i < len(sample_at) and game.turn_count >= sample_at[next_i]:
            samples.append([len(game._cells[p]) for p in range(T.N_PLAYERS)])
            next_i += 1
        p = game.current_player
        move = agents[p].select_move(game)
        if move is None:
            game.end_turn()
        else:
            game.attack(*move)

    final = [len(game._cells[p]) for p in range(T.N_PLAYERS)]
    if sample_at:                      # 早く決着した分は最終形で埋める
        while len(samples) < len(sample_at):
            samples.append(final)

    return {
        "winner": game.winner(),                                  # 決着しなければ None
        "turns": game.turn_count,
        "cells": final,
        "samples": samples,
    }


def play_match(specs, n_games=200, seed=0, max_turns=MAX_TURNS, verbose=True):
    """
    specs（5体）を席替えしながら n_games 回戦わせる。

    席順で有利不利が出るので、試合ごとに席をローテーションして打ち消す。
    戻り値: 各specの勝率リスト（specsと同じ並び）
    """
    n = len(specs)
    if n != T.N_PLAYERS:
        raise ValueError(f"specsは{T.N_PLAYERS}体必要です（今は{n}体）")

    wins = [0] * n
    cells_sum = [0] * n
    draws = 0
    turns_sum = 0
    total_cells = T.ROWS * T.COLS
    start = time.time()

    for g in range(n_games):
        shift = g % n
        # 席p に座るのは specs[(p + shift) % n]
        seat_to_spec = [(p + shift) % n for p in range(n)]
        seating = [specs[i] for i in seat_to_spec]

        result = run_game(seating, seed=seed + g, max_turns=max_turns)
        turns_sum += result["turns"]
        for p in range(n):
            cells_sum[seat_to_spec[p]] += result["cells"][p]
        if result["winner"] is None:
            draws += 1
        else:
            wins[seat_to_spec[result["winner"]]] += 1

    elapsed = time.time() - start
    rates = [w / n_games for w in wins]
    shares = [cs / n_games / total_cells for cs in cells_sum]

    if verbose:
        print(f"\n{n_games}戦  平均{turns_sum / n_games:.0f}ターン  "
              f"引き分け{draws}  ({elapsed:.1f}秒, {n_games / elapsed:.0f}試合/秒)")
        print(f"{'CPU':<22}{'勝率':>10}{'支配率':>12}")
        print("-" * 46)
        for i, spec in enumerate(specs):
            r = rates[i]
            ci = 1.96 * math.sqrt(max(r * (1 - r), 1e-9) / n_games)
            print(f"{spec.name:<22}{r * 100:>6.1f}%±{ci * 100:<4.1f}{shares[i] * 100:>10.1f}%")
        print("（5体なので互角なら勝率20.0% / 支配率20.0%）")

    return {"win_rate": rates, "share": shares, "draws": draws,
            "avg_turns": turns_sum / n_games}


if __name__ == "__main__":
    # --- 実験1: thresholdを変えるとどうなるか ---
    print("=== 実験1: 攻める最低勝率(threshold)の比較 ===")
    specs = [
        AgentSpec("prob th=0.20", "prob", {"threshold": 0.20}),
        AgentSpec("prob th=0.35", "prob", {"threshold": 0.35}),
        AgentSpec("prob th=0.45", "prob", {"threshold": 0.45}),
        AgentSpec("prob th=0.55", "prob", {"threshold": 0.55}),
        AgentSpec("prob th=0.65", "prob", {"threshold": 0.65}),
    ]
    play_match(specs, n_games=200)

    # --- 実験2: ベースラインとの比較 ---
    print("\n=== 実験2: 単純CPUとの比較 ===")
    specs = [
        AgentSpec("prob th=0.55", "prob", {"threshold": 0.55}),
        AgentSpec("prob th=0.45", "prob", {"threshold": 0.45}),
        AgentSpec("greedy", "greedy", {}),
        AgentSpec("random", "random", {}),
        AgentSpec("random", "random", {}),
    ]
    play_match(specs, n_games=200)

    # --- 実験3: 指標のブレを見る（同じ相手を別の乱数で2回） ---
    print("\n=== 実験3: 評価指標のブレ（同じ設定を別シードで2回） ===")
    specs = [
        AgentSpec("prob th=0.55", "prob", {"threshold": 0.55}),
        AgentSpec("prob th=0.50", "prob", {"threshold": 0.50}),
        AgentSpec("prob th=0.45", "prob", {"threshold": 0.45}),
        AgentSpec("prob th=0.40", "prob", {"threshold": 0.40}),
        AgentSpec("prob th=0.35", "prob", {"threshold": 0.35}),
    ]
    a = play_match(specs, n_games=100, seed=0, verbose=False)
    b = play_match(specs, n_games=100, seed=9000, verbose=False)
    print(f"{'CPU':<16}{'勝率(1回目/2回目)':>22}{'支配率(1回目/2回目)':>24}")
    for i, spec in enumerate(specs):
        print(f"{spec.name:<16}"
              f"{a['win_rate'][i] * 100:>10.1f}% /{b['win_rate'][i] * 100:>8.1f}%"
              f"{a['share'][i] * 100:>14.1f}% /{b['share'][i] * 100:>8.1f}%")
    print("→ ブレが小さい指標ほど、学習フェーズで使える「点数」として優秀")