"""
gui.py  ---  マウスで遊べる画面（pygame版）

必要:  pip install pygame
実行:  python gui.py

操作:
  自分のマス（兵士2以上）をクリック  → 選択（白枠）
  黄枠が出た隣の敵マスをクリック      → 攻撃
  選択中のマスをもう一度クリック      → 選択解除
  「ターン終了」ボタン                → 増援を受け取ってCPUのターンへ
"""

import asyncio
import os

import pygame
import territory as T
from agents import ProbAgent, EvalAgent

# ===== 見た目の設定 =====
CELL = 54
BOARD_X, BOARD_Y = 24, 70
BOARD_W, BOARD_H = T.COLS * CELL, T.ROWS * CELL
WIDTH = BOARD_W + BOARD_X * 2
HEIGHT = 700

BG = (28, 30, 36)
PANEL_BG = (40, 43, 52)
LINE = (20, 22, 26)
TEXT = (235, 238, 245)
SUB = (150, 156, 170)
SELECT = (255, 255, 255)
TARGET = (255, 214, 60)

PLAYER_COLORS = [
    (214, 69, 69),    # A 赤
    (66, 122, 216),   # B 青
    (76, 172, 96),    # C 緑
    (226, 160, 48),   # D 橙
    (156, 100, 200),  # E 紫
]
NAMES = "ABCDE"
HUMAN = 0
CPU_DELAY = 350   # CPUの1手ごとの待ち時間(ミリ秒)

# CPUごとの性格（threshold: 攻める最低勝率, sharpness: 高勝率の手への偏り）
# CPUごとの性格。("eval", {...}) にすると評価関数CPU、("prob", {...}) は勝率CPU
GEN3 = {
    "cells": 1.000, "troops": 5.802, "safe_cells": 0.000, "max_group": 6.000,
    "risk": 0.000, "waste": 0.284, "exposure": 4.000, "leader": 0.000,
}
GEN3_PARAMS = {"depth": 2, "top_k": 10, "weights": GEN3,
               "min_prob": 0.311, "margin": -0.389,
               "k_follow": 3.000, "k_border": 1.271}

GEN2 = {
    "cells": 1.000, "troops": 4.000, "safe_cells": 0.000, "max_group": 2.276,
    "risk": 1.314, "waste": 1.051, "exposure": 1.000, "leader": 2.000,
}
GEN2_PARAMS = {"depth": 2, "top_k": 10, "weights": GEN2,
               "min_prob": 0.416, "margin": -0.164,
               "k_follow": 0.508, "k_border": 0.547}

CPU_PROFILES = {
    1: ("eval", GEN3_PARAMS),   # B 3回目の学習
    2: ("eval", GEN3_PARAMS),   # C 3回目の学習
    3: ("eval", GEN2_PARAMS),   # D 2回目の学習（depth=2版）
    4: ("eval", GEN2_PARAMS),   # E 2回目の学習（depth=2版）
}


def make_agent(kind, params, rng):
    return (EvalAgent(rng=rng, **params) if kind == "eval"
            else ProbAgent(rng=rng, **params))


BUNDLED_FONT = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                            "assets", "NotoSansJP-game.ttf")


def load_font(size, bold=False):
    """日本語が出るフォントを用意する。

    ブラウザ版(pygbag)にはOSの日本語フォントが存在せず、探しても見つからない。
    そのため同梱した assets/NotoSansJP-game.ttf を最優先で使う。
    同梱フォントが無いときだけ、これまで通りOSのフォントを探す。
    """
    if os.path.exists(BUNDLED_FONT):
        font = pygame.font.Font(BUNDLED_FONT, size)
        font.bold = bold
        return font
    for name in ["Meiryo", "Yu Gothic", "MS Gothic", "Noto Sans CJK JP",
                 "Hiragino Sans", "TakaoGothic", "DejaVu Sans"]:
        path = pygame.font.match_font(name, bold=bold)
        if path:
            return pygame.font.Font(path, size)
    return pygame.font.Font(None, size)


class App:
    def __init__(self):
        pygame.init()
        self.screen = pygame.display.set_mode((WIDTH, HEIGHT))
        pygame.display.set_caption("陣取りゲーム")
        self.clock = pygame.time.Clock()

        self.font_cell = load_font(20, bold=True)
        self.font = load_font(17)
        self.font_big = load_font(24, bold=True)
        self.font_small = load_font(14)

        self.game = T.Game()
        self.agents = {p: make_agent(*CPU_PROFILES[p], rng=self.game.rng)
                       for p in range(T.N_PLAYERS) if p != HUMAN}

        self.selected = None      # 選択中の自分のマス (r, c)
        self.logs = []
        self.log_scroll = 0       # 一番下(最新)からさかのぼった行数
        self.log_rect = pygame.Rect(0, 0, 0, 0)
        self.log_max_scroll = 0
        self.state = "human" if self.game.current_player == HUMAN else "cpu"
        self.next_cpu_time = 0
        self.end_button = pygame.Rect(WIDTH - 174, 20, 150, 36)

    # ---------- 補助 ----------
    def log(self, text):
        self.logs.append(text)
        if len(self.logs) > 500:
            self.logs = self.logs[-500:]

    def cell_rect(self, r, c):
        return pygame.Rect(BOARD_X + c * CELL, BOARD_Y + r * CELL, CELL, CELL)

    def cell_at(self, pos):
        x, y = pos
        if not (BOARD_X <= x < BOARD_X + BOARD_W and BOARD_Y <= y < BOARD_Y + BOARD_H):
            return None
        return (y - BOARD_Y) // CELL, (x - BOARD_X) // CELL

    def targets_of(self, cell):
        """選択中のマスから攻撃できる相手マスの集合"""
        if cell is None:
            return set()
        r, c = cell
        return {(nr, nc) for nr, nc in self.game.neighbors(r, c)
                if self.game.owner[nr][nc] != HUMAN}

    def describe(self, res):
        mark = "○占領" if res["win"] else "×失敗"
        return (f"{NAMES[res['player']]} {res['from']}→{res['to']}  "
                f"{res['atk_n']}個={res['atk_roll']} vs {res['def_n']}個={res['def_roll']}  {mark}")

    # ---------- 進行 ----------
    def end_turn(self):
        self.selected = None
        p = self.game.current_player
        placed = self.game.end_turn()
        self.log(f"— {NAMES[p]} 増援 +{placed} —")
        self.state = "human" if self.game.current_player == HUMAN else "cpu"
        self.next_cpu_time = pygame.time.get_ticks() + CPU_DELAY

    def step_cpu(self):
        p = self.game.current_player
        move = self.agents[p].select_move(self.game)
        if move is None:
            self.end_turn()
        else:
            res = self.game.attack(*move)
            self.log(self.describe(res))
        self.next_cpu_time = pygame.time.get_ticks() + CPU_DELAY

    def click(self, pos):
        if self.game.is_over() or self.state != "human":
            return
        if self.end_button.collidepoint(pos):
            self.end_turn()
            return
        cell = self.cell_at(pos)
        if cell is None:
            return
        r, c = cell
        if self.game.owner[r][c] == HUMAN:
            # 自分のマス：選択 / 解除 / 選び直し
            if cell == self.selected:
                self.selected = None
            elif self.game.soldiers[r][c] >= T.MIN_ATTACK:
                self.selected = cell
            else:
                self.log("兵士が1のマスからは攻撃できません")
        elif self.selected and cell in self.targets_of(self.selected):
            res = self.game.attack(self.selected, cell)
            self.log(self.describe(res))
            self.selected = None

    # ---------- 描画 ----------
    def draw_board(self):
        targets = self.targets_of(self.selected) if self.state == "human" else set()
        for r in range(T.ROWS):
            for c in range(T.COLS):
                rect = self.cell_rect(r, c)
                pygame.draw.rect(self.screen, PLAYER_COLORS[self.game.owner[r][c]],
                                 rect, border_radius=6)
                pygame.draw.rect(self.screen, LINE, rect, 2, border_radius=6)

                n = str(self.game.soldiers[r][c])
                shadow = self.font_cell.render(n, True, (0, 0, 0))
                label = self.font_cell.render(n, True, (255, 255, 255))
                pos = label.get_rect(center=rect.center)
                self.screen.blit(shadow, pos.move(1, 1))
                self.screen.blit(label, pos)

                if (r, c) in targets:
                    pygame.draw.rect(self.screen, TARGET, rect, 4, border_radius=6)
        if self.selected:
            pygame.draw.rect(self.screen, SELECT, self.cell_rect(*self.selected),
                             4, border_radius=6)

    def draw_header(self):
        if self.game.is_over():
            w = self.game.winner()
            text = f"ゲーム終了  勝者: {NAMES[w]}"
            color = PLAYER_COLORS[w]
        elif self.state == "human":
            text = "あなたのターン"
            color = PLAYER_COLORS[HUMAN]
        else:
            text = f"CPU {NAMES[self.game.current_player]} のターン"
            color = PLAYER_COLORS[self.game.current_player]
        self.screen.blit(self.font_big.render(text, True, color), (BOARD_X, 22))

        if self.state == "human" and not self.game.is_over():
            pygame.draw.rect(self.screen, (86, 96, 120), self.end_button, border_radius=8)
            label = self.font.render("ターン終了", True, TEXT)
            self.screen.blit(label, label.get_rect(center=self.end_button.center))

    def draw_panel(self):
        panel = pygame.Rect(BOARD_X, BOARD_Y + BOARD_H + 16,
                            BOARD_W, HEIGHT - (BOARD_Y + BOARD_H + 16) - 20)
        pygame.draw.rect(self.screen, PANEL_BG, panel, border_radius=10)

        # --- 左：陣地数と兵力 ---
        x, y = panel.x + 18, panel.y + 16
        self.screen.blit(self.font_small.render("陣地 / 兵力", True, SUB), (x, y))
        y += 24
        total_cells = T.ROWS * T.COLS
        for p in range(T.N_PLAYERS):
            cells = len(self.game.cells_of(p))
            troops = self.game.total_soldiers(p)
            pygame.draw.rect(self.screen, PLAYER_COLORS[p], (x, y + 4, 16, 16), border_radius=4)
            name = f"{NAMES[p]}{'(あなた)' if p == HUMAN else ''}"
            self.screen.blit(self.font.render(name, True, TEXT), (x + 26, y + 2))

            if cells == 0:
                self.screen.blit(self.font.render("脱落", True, SUB), (x + 120, y + 2))
            else:
                stat = f"{cells:>3} マス   兵力 {troops:>3}"
                self.screen.blit(self.font.render(stat, True, TEXT), (x + 120, y + 2))
                # 支配率のバー
                bar = pygame.Rect(x + 290, y + 8, 140, 10)
                pygame.draw.rect(self.screen, (60, 64, 76), bar, border_radius=5)
                fill = pygame.Rect(bar.x, bar.y, int(bar.w * cells / total_cells), 10)
                pygame.draw.rect(self.screen, PLAYER_COLORS[p], fill, border_radius=5)
            y += 26

        # --- 右：戦闘ログ（マウスホイールでスクロール可） ---
        lx, ly = panel.x + 470, panel.y + 16
        self.screen.blit(self.font_small.render("戦闘ログ", True, SUB), (lx, ly))
        ly += 24

        line_h = 20
        self.log_rect = pygame.Rect(lx, ly, panel.right - lx - 12, panel.bottom - ly - 8)
        visible_lines = max(1, self.log_rect.height // line_h)
        self.log_max_scroll = max(0, len(self.logs) - visible_lines)
        self.log_scroll = min(self.log_scroll, self.log_max_scroll)

        start = max(0, len(self.logs) - visible_lines - self.log_scroll)
        shown = self.logs[start:start + visible_lines]

        self.screen.set_clip(self.log_rect)
        y = self.log_rect.y
        for line in shown:
            self.screen.blit(self.font_small.render(line, True, TEXT), (self.log_rect.x, y))
            y += line_h
        self.screen.set_clip(None)

        if self.log_max_scroll > 0:
            track = pygame.Rect(self.log_rect.right - 4, self.log_rect.y, 3, self.log_rect.height)
            pygame.draw.rect(self.screen, (60, 64, 76), track, border_radius=2)
            thumb_h = max(16, int(track.height * visible_lines / len(self.logs)))
            frac_from_top = 1 - (self.log_scroll / self.log_max_scroll)
            thumb = pygame.Rect(track.x, track.y + int((track.height - thumb_h) * frac_from_top),
                                track.width, thumb_h)
            pygame.draw.rect(self.screen, (140, 148, 168), thumb, border_radius=2)

    async def run(self):
        running = True
        while running:
            for event in pygame.event.get():
                if event.type == pygame.QUIT:
                    running = False
                elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                    self.click(event.pos)
                elif event.type == pygame.MOUSEWHEEL:
                    if self.log_rect.collidepoint(pygame.mouse.get_pos()):
                        self.log_scroll = max(0, min(self.log_max_scroll,
                                                     self.log_scroll + event.y))

            if (self.state == "cpu" and not self.game.is_over()
                    and pygame.time.get_ticks() >= self.next_cpu_time):
                self.step_cpu()

            self.screen.fill(BG)
            self.draw_header()
            self.draw_board()
            self.draw_panel()
            pygame.display.flip()
            self.clock.tick(60)

            # ブラウザ版では、ここで一瞬だけ制御をブラウザ側へ返す必要がある。
            # ブラウザは「画面の描き替え」も「クリックの受け取り」も自分の番が
            # 回ってこないと処理できないため、これが無いとタブが固まる。
            # PC版では単に「何もしない待機」になるだけで、動作は変わらない。
            await asyncio.sleep(0)

        pygame.quit()


if __name__ == "__main__":
    asyncio.run(App().run())