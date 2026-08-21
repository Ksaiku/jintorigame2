"""
territory.py  ---  陣取りゲームの「ルール部分（エンジン）」

画面表示や操作は一切含めない。
ここが正しく動けば、あとから CUI でも GUI でも AI でも自由に載せ替えられる。
"""

import random

# ===== 調整できる設定値（あとで機械学習の対象にもなる） =====
ROWS = 8                 # 縦
COLS = 16                # 横
N_PLAYERS = 5            # 色の数
INITIAL_SOLDIERS = 100   # 各プレイヤーの初期兵士数（合計）
MAX_SOLDIERS = 8         # 1マスに置ける兵士の上限
MIN_ATTACK = 2           # 攻撃に必要な最低兵士数
REINFORCE_DIVISOR = 1    # ターン終了時の増援 = 自分のマス数 // この値


# 隣接マス表を最初に1回だけ作っておく（毎回計算すると遅い）
NEIGHBORS = [[tuple((r + dr, c + dc)
                    for dr, dc in ((-1, 0), (1, 0), (0, -1), (0, 1))
                    if 0 <= r + dr < ROWS and 0 <= c + dc < COLS)
              for c in range(COLS)] for r in range(ROWS)]


class Game:
    def __init__(self, seed=None):
        self.rng = random.Random(seed)
        # owner[r][c] = プレイヤー番号(0〜4), soldiers[r][c] = 兵士数(1〜8)
        self.owner = [[0] * COLS for _ in range(ROWS)]
        self.soldiers = [[0] * COLS for _ in range(ROWS)]
        self.current_player = 0
        self.turn_count = 0
        # _cells[p] = プレイヤーpが持つマスの集合。毎回盤面を走査せずに済ませるため
        self._cells = [set() for _ in range(N_PLAYERS)]
        self._setup()

    # ---------- 初期配置 ----------
    def _setup(self):
        cells = [(r, c) for r in range(ROWS) for c in range(COLS)]
        self.rng.shuffle(cells)
        # マスをできるだけ均等に配る（128 / 5 = 26,26,26,25,25）
        for i, (r, c) in enumerate(cells):
            p = i % N_PLAYERS
            self.owner[r][c] = p
            self._cells[p].add((r, c))

        # 各プレイヤーに兵士 INITIAL_SOLDIERS を配る
        for p in range(N_PLAYERS):
            my = self.cells_of(p)
            for (r, c) in my:
                self.soldiers[r][c] = 1          # まず全マスに1ずつ
            remaining = INITIAL_SOLDIERS - len(my)
            capacity = len(my) * (MAX_SOLDIERS - 1)
            remaining = min(remaining, capacity)  # 入りきらない分は捨てる
            while remaining > 0:
                r, c = self.rng.choice(my)
                if self.soldiers[r][c] < MAX_SOLDIERS:
                    self.soldiers[r][c] += 1
                    remaining -= 1

    # ---------- 盤面を調べる ----------
    def neighbors(self, r, c):
        """上下左右の隣接マスを返す"""
        return NEIGHBORS[r][c]

    def cells_of(self, player):
        return list(self._cells[player])

    def n_cells(self, player):
        return len(self._cells[player])

    def total_soldiers(self, player):
        return sum(self.soldiers[r][c] for r, c in self._cells[player])

    def alive_players(self):
        return [p for p in range(N_PLAYERS) if self._cells[p]]

    def is_over(self):
        return sum(1 for cs in self._cells if cs) <= 1

    def winner(self):
        alive = self.alive_players()
        return alive[0] if len(alive) == 1 else None

    def legal_moves(self, player=None):
        """((攻撃元), (攻撃先)) のリストを返す。AIはここを見て手を選ぶ"""
        if player is None:
            player = self.current_player
        moves = []
        owner, soldiers = self.owner, self.soldiers
        for (r, c) in self._cells[player]:
            if soldiers[r][c] < MIN_ATTACK:
                continue
            for (nr, nc) in NEIGHBORS[r][c]:
                if owner[nr][nc] != player:
                    moves.append(((r, c), (nr, nc)))
        return moves

    def clone(self):
        """盤面のコピーを作る。「もしこう攻めたら」を試算するために使う"""
        g = Game.__new__(Game)
        g.rng = self.rng
        g.owner = [row[:] for row in self.owner]
        g.soldiers = [row[:] for row in self.soldiers]
        g._cells = [set(cs) for cs in self._cells]
        g.current_player = self.current_player
        g.turn_count = self.turn_count
        return g

    # ---------- 行動 ----------
    def roll(self, n):
        return sum(self.rng.randint(1, 6) for _ in range(n))

    def attack(self, frm, to):
        """攻撃を実行して結果の辞書を返す。反則手なら ValueError"""
        (r, c), (nr, nc) = frm, to
        p = self.owner[r][c]
        if p != self.current_player:
            raise ValueError("自分のマスではありません")
        if self.soldiers[r][c] < MIN_ATTACK:
            raise ValueError(f"兵士が{MIN_ATTACK}未満のマスからは攻撃できません")
        if self.owner[nr][nc] == p:
            raise ValueError("自分のマスは攻撃できません")
        if (nr, nc) not in NEIGHBORS[r][c]:
            raise ValueError("隣接していません")

        atk_n = self.soldiers[r][c]
        def_n = self.soldiers[nr][nc]
        atk_roll = self.roll(atk_n)
        def_roll = self.roll(def_n)
        win = atk_roll > def_roll            # 同数は攻撃側の負け
        self.apply_result(frm, to, win)

        return {"from": frm, "to": to, "player": p, "win": win,
                "atk_n": atk_n, "def_n": def_n,
                "atk_roll": atk_roll, "def_roll": def_roll}

    def apply_result(self, frm, to, win):
        """サイコロを振らずに勝敗だけ指定して結果を反映する（試算用）"""
        (r, c), (nr, nc) = frm, to
        p = self.owner[r][c]
        atk_n = self.soldiers[r][c]
        self.soldiers[r][c] = 1              # 勝敗に関わらず攻撃元は1になる
        if win:
            self._cells[self.owner[nr][nc]].discard((nr, nc))
            self._cells[p].add((nr, nc))
            self.owner[nr][nc] = p
            self.soldiers[nr][nc] = atk_n - 1

    def end_turn(self):
        """増援を配って次のプレイヤーへ。配った数を返す"""
        p = self.current_player
        my = self.cells_of(p)
        n = len(my) // REINFORCE_DIVISOR
        placed = 0
        for _ in range(n):
            open_cells = [(r, c) for r, c in my if self.soldiers[r][c] < MAX_SOLDIERS]
            if not open_cells:
                break
            r, c = self.rng.choice(open_cells)
            self.soldiers[r][c] += 1
            placed += 1

        # 次の「生きている」プレイヤーへ
        for i in range(1, N_PLAYERS + 1):
            nxt = (p + i) % N_PLAYERS
            if self._cells[nxt]:
                self.current_player = nxt
                break
        self.turn_count += 1
        return placed