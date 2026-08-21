"""
陣取りゲーム : ルール部分（GUIなし）

このファイルには「盤面のデータ」と「ルール」だけを書く。
画面表示やマウス操作は main.py に分ける。

なぜ分けるのか？
  最終的に「CPU同士を何万回も戦わせて機械学習する」段階が来る。
  そのとき画面描画があると遅くて話にならない。
  ルールだけを独立させておけば、game.py を高速でぐるぐる回せる。
"""

import random

# --- ゲームの設定値（あとで調整しやすいよう定数にまとめる） ---
ROWS = 8                  # 縦のマス数
COLS = 16                 # 横のマス数
NUM_PLAYERS = 5           # 色（プレイヤー）の数
MAX_SOLDIERS = 8          # 1マスに置ける兵士の上限
SOLDIERS_PER_PLAYER = 64  # 各プレイヤーの初期兵士の合計


def neighbors(r, c):
    """マス (r, c) の上下左右のうち、盤面の内側にあるものを順に返す。

    yield を使うと「呼ばれるたびに1個ずつ返す」関数になる（ジェネレータ）。
    for nr, nc in neighbors(r, c): のように使える。
    """
    for dr, dc in ((-1, 0), (1, 0), (0, -1), (0, 1)):
        nr, nc = r + dr, c + dc
        if 0 <= nr < ROWS and 0 <= nc < COLS:
            yield nr, nc


class Board:
    """盤面そのもの。

    owner[r][c]    … そのマスの持ち主（0〜4のプレイヤー番号）
    soldiers[r][c] … そのマスの兵士の数（1〜8）

    「色」と「数字」を別々の2次元リストで持つのがポイント。
    1つのリストにタプルで詰め込むより、後の処理が圧倒的に書きやすい。
    """

    def __init__(self, seed=None):
        # seed を固定すると毎回まったく同じ盤面が作れる。
        # バグを再現したいときに死ぬほど役立つので、最初から入れておく。
        self.rng = random.Random(seed)
        self.owner = [[-1] * COLS for _ in range(ROWS)]     # -1 = まだ誰のものでもない
        self.soldiers = [[0] * COLS for _ in range(ROWS)]
        self._assign_territories()
        self._assign_soldiers()

    # ------------------------------------------------------------------
    # 初期配置
    # ------------------------------------------------------------------
    def _target_cell_counts(self):
        """各プレイヤーが持つべきマス数を決める。128 ÷ 5 = 25 あまり 3。
        → [26, 26, 26, 25, 25] のように、あまりを先頭から1枚ずつ配る。
        """
        total = ROWS * COLS
        base, rest = divmod(total, NUM_PLAYERS)
        return [base + (1 if i < rest else 0) for i in range(NUM_PLAYERS)]

    def _assign_territories(self):
        """領地を配る。

        考え方（種まき方式）:
          1. 5人分の「種」をランダムなマスに置く
          2. 全員が順番に、自分の領地に隣接する空きマスを1つ取る
          3. 目標のマス数に達するまで繰り返す

        単純に全マスをシャッフルして配ると領地がバラバラに散らばり、
        「隣接するマスにしか攻められない」というルールが機能しなくなる。
        この方式なら各プレイヤーの領地が1つの塊（連結）になる。
        """
        targets = self._target_cell_counts()
        counts = [0] * NUM_PLAYERS

        all_cells = [(r, c) for r in range(ROWS) for c in range(COLS)]
        self.rng.shuffle(all_cells)

        # 1. 種まき
        for p in range(NUM_PLAYERS):
            r, c = all_cells.pop()
            self.owner[r][c] = p
            counts[p] = 1

        remaining = ROWS * COLS - NUM_PLAYERS

        # 2〜3. 順番に広げる
        while remaining > 0:
            progressed = False
            for p in range(NUM_PLAYERS):
                if counts[p] >= targets[p]:
                    continue
                cell = self._pick_growth_cell(p)
                if cell is None:
                    continue
                r, c = cell
                self.owner[r][c] = p
                counts[p] += 1
                remaining -= 1
                progressed = True
                if remaining == 0:
                    break
            if not progressed:
                break  # 誰も広げられない = 空きマスが尽きた（保険）

    def _pick_growth_cell(self, player):
        """player の領地に隣接する空きマスを1つランダムに選ぶ。

        隣に空きが無ければ、盤面のどこでもいいので空きマスを返す
        （他プレイヤーに囲まれて詰んだ場合の逃げ道）。
        """
        frontier = []
        for r in range(ROWS):
            for c in range(COLS):
                if self.owner[r][c] != player:
                    continue
                for nr, nc in neighbors(r, c):
                    if self.owner[nr][nc] == -1:
                        frontier.append((nr, nc))
        if not frontier:
            frontier = [(r, c)
                        for r in range(ROWS)
                        for c in range(COLS)
                        if self.owner[r][c] == -1]
        if not frontier:
            return None
        return self.rng.choice(frontier)

    def _assign_soldiers(self):
        """兵士を配る。全員が同じ合計（SOLDIERS_PER_PLAYER）になるようにする。

          1. 自分の全マスに 1 ずつ置く（空のマスは存在しないため）
          2. 残りを、上限8に達していないマスへランダムに1ずつ足す
        """
        for p in range(NUM_PLAYERS):
            cells = self.cells_of(p)
            for r, c in cells:
                self.soldiers[r][c] = 1

            extra = SOLDIERS_PER_PLAYER - len(cells)
            while extra > 0:
                candidates = [(r, c) for (r, c) in cells
                              if self.soldiers[r][c] < MAX_SOLDIERS]
                if not candidates:
                    break  # 全マスが8になった（今の設定では起きない）
                r, c = self.rng.choice(candidates)
                self.soldiers[r][c] += 1
                extra -= 1

    # ------------------------------------------------------------------
    # 参照用のヘルパー
    # ------------------------------------------------------------------
    def cells_of(self, player):
        """player が所有するマスの一覧 [(r, c), ...] を返す。"""
        return [(r, c)
                for r in range(ROWS)
                for c in range(COLS)
                if self.owner[r][c] == player]

    def total_soldiers(self, player):
        return sum(self.soldiers[r][c] for r, c in self.cells_of(player))

    def to_text(self):
        """ターミナルで盤面を確認するための文字列。'色番号:兵士数' で表示。"""
        lines = []
        for r in range(ROWS):
            lines.append(" ".join(f"{self.owner[r][c]}:{self.soldiers[r][c]}"
                                  for c in range(COLS)))
        return "\n".join(lines)


if __name__ == "__main__":
    # このファイルを直接実行したときだけ動く確認用コード。
    # main.py から import されたときは実行されない。
    board = Board(seed=0)
    print(board.to_text())
    print()
    for p in range(NUM_PLAYERS):
        print(f"プレイヤー{p}: マス数={len(board.cells_of(p)):3d}  "
              f"兵士合計={board.total_soldiers(p):3d}")