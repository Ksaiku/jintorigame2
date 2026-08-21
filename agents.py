"""
agents.py  ---  CPUの「思考」だけをまとめたファイル

エージェントは select_move(game) を持ち、
  ((攻撃元), (攻撃先))  … 攻撃する
  None                  … もう攻撃しない（ターン終了）
のどちらかを返す。この形を守っておけば、あとで強いAIに差し替えるとき
GUI側を一切触らずに済む。
"""

import random

import evaluation
from probability import win_prob
from territory import NEIGHBORS


class ProbAgent:
    """
    勝率を計算して攻める、確率ベースのCPU。

    調整できる引数（後の機械学習で最適化する対象）:
      threshold : この勝率未満の攻撃はしない（0.47未満にすると同数対決も挑む）
      sharpness : 手の選び方の鋭さ。0=完全ランダム、大きいほど高勝率の手に偏る
      stop_prob : 攻撃候補があっても、この確率でターンを終える（引き際）
    """

    def __init__(self, threshold=0.40, sharpness=6.0, stop_prob=0.0, rng=None):
        self.threshold = threshold
        self.sharpness = sharpness
        self.stop_prob = stop_prob
        self.rng = rng or random.Random()

    def select_move(self, game):
        candidates = []
        for frm, to in game.legal_moves():
            p = win_prob(game.soldiers[frm[0]][frm[1]],
                         game.soldiers[to[0]][to[1]])
            if p >= self.threshold:
                candidates.append((p, (frm, to)))
        if not candidates:
            return None
        if self.rng.random() < self.stop_prob:
            return None
        # 勝率に応じた重み付きランダム選択
        weights = [p ** self.sharpness for p, _ in candidates]
        return self.rng.choices([m for _, m in candidates], weights=weights)[0]


class GreedyAgent:
    """兵士数の差だけを見る単純なCPU。差が大きい手を優先する。"""

    def __init__(self, margin=1, rng=None):
        self.margin = margin          # 「自分 - 相手」がこの値以上なら攻める
        self.rng = rng or random.Random()

    def select_move(self, game):
        scored = []
        for frm, to in game.legal_moves():
            atk = game.soldiers[frm[0]][frm[1]]
            dfn = game.soldiers[to[0]][to[1]]
            if atk - dfn >= self.margin:
                scored.append((atk - dfn, (frm, to)))
        if not scored:
            return None
        best = max(s for s, _ in scored)
        return self.rng.choice([m for s, m in scored if s == best])


class RandomAgent:
    """完全ランダム。強さの比較基準（ベースライン）用。"""

    def __init__(self, rng=None):
        self.rng = rng or random.Random()

    def select_move(self, game):
        moves = game.legal_moves()
        if not moves or self.rng.random() < 0.2:   # 2割の確率でターン終了
            return None
        return self.rng.choice(moves)


class EvalAgent:
    """
    「攻撃しなかった場合」と「この作戦を実行した場合」を試算して比べるCPU。

    depth を2以上にすると、1手目だけでは損でも続けて攻めれば得になる
    「一連の攻撃作戦」を自分で見つけられる。

    調整できる引数（学習の対象）:
      weights   : 評価関数の重み（evaluation.DEFAULT_WEIGHTS を参照）
      depth     : 何手続けて読むか
      top_k     : 各段階で検討する候補手の数（多いほど賢いが遅い）
      min_prob  : この勝率未満の手は最初から候補にしない
      margin    : 「攻撃しない」に対してこれ以上得でないと攻撃しない（慎重さ）
    """

    def __init__(self, weights=None, depth=2, top_k=10, min_prob=0.25,
                 margin=0.0, k_follow=0.5, k_border=0.15, rng=None):
        self.weights = dict(weights) if weights else dict(evaluation.DEFAULT_WEIGHTS)
        self.depth = depth
        self.top_k = top_k
        self.min_prob = min_prob
        self.margin = margin
        self.k_follow = k_follow      # 連続攻撃の芽をどれだけ重視するか
        self.k_border = k_border      # 国境が伸びないことをどれだけ重視するか
        self.rng = rng or random.Random()

    def quick_score(self, game, player, frm, to, p_win):
        """
        候補を絞り込むための簡易点数。本評価は重いので、まずここで順位をつける。

        盤面が飽和すると勝率100%近い手が何十個も並ぶ。勝率だけで並べると
        その中の順序が実質ランダムになり、良い手が候補から漏れる。
        そこで勝率に加えて、次の3点を安く見積もって順位をつける:
          follow : 取った後、そのマスからさらに攻めやすいか（連続攻撃の芽）
          border : 取ると味方に囲まれるか（国境が伸びないか）
          group  : 大きな塊に隣接しているか
        """
        (r, c), (tr, tc) = frm, to
        owner, soldiers = game.owner, game.soldiers
        atk_after = max(soldiers[r][c] - 1, 1)
        mine = enemy = 0
        follow = 0.0
        for nb in NEIGHBORS[tr][tc]:
            if owner[nb[0]][nb[1]] == player:
                mine += 1
            else:
                enemy += 1
                follow = max(follow, win_prob(atk_after, soldiers[nb[0]][nb[1]]))
        border = mine - enemy          # 大きいほど国境が伸びない
        return p_win * (1.0 + self.k_follow * follow + self.k_border * border)

    def candidates(self, game, player):
        """簡易点数の高い順に top_k 手だけ検討する（全部見ると遅すぎる）"""
        scored = []
        for frm, to in game.legal_moves(player):
            p = win_prob(game.soldiers[frm[0]][frm[1]],
                         game.soldiers[to[0]][to[1]])
            if p >= self.min_prob:
                scored.append((self.quick_score(game, player, frm, to, p),
                               p, frm, to))
        scored.sort(key=lambda x: -x[0])
        return [(p, frm, to) for _, p, frm, to in scored[:self.top_k]]

    def _best_value(self, game, player, depth):
        """この盤面から最善を尽くしたときの点数（攻撃をやめる選択肢も含む）"""
        best = evaluation.evaluate(game, player, self.weights)   # 何もしない場合
        if depth <= 0:
            return best
        for p_win, frm, to in self.candidates(game, player):
            g_win = game.clone(); g_win.apply_result(frm, to, True)
            g_lose = game.clone(); g_lose.apply_result(frm, to, False)
            value = (p_win * self._best_value(g_win, player, depth - 1)
                     + (1 - p_win) * self._best_value(g_lose, player, depth - 1))
            if value > best:
                best = value
        return best

    def select_move(self, game):
        player = game.current_player
        stay = evaluation.evaluate(game, player, self.weights)   # 攻撃しない場合
        best_value = stay + self.margin
        best_move = None
        for p_win, frm, to in self.candidates(game, player):
            g_win = game.clone(); g_win.apply_result(frm, to, True)
            g_lose = game.clone(); g_lose.apply_result(frm, to, False)
            value = (p_win * self._best_value(g_win, player, self.depth - 1)
                     + (1 - p_win) * self._best_value(g_lose, player, self.depth - 1))
            if value > best_value:
                best_value = value
                best_move = (frm, to)
        return best_move