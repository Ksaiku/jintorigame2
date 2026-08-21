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

# 陣地/兵力・戦闘ログのパネル
PANEL_Y = BOARD_Y + BOARD_H + 16
PANEL_TOP_PAD = 16
PANEL_TITLE_H = 24
PANEL_ROW_H = 26
PANEL_BOTTOM_PAD = 14
# 高さは決め打ちせず、実際に描く行数(プレイヤー数)から逆算する。
# こうしておけば、行の高さやプレイヤー数を変えても自動でつじつまが合う。
PANEL_H = PANEL_TOP_PAD + PANEL_TITLE_H + T.N_PLAYERS * PANEL_ROW_H + PANEL_BOTTOM_PAD

# 画面下部のルール説明
RULES_LINES = [
    "操作: 自分のマス(兵力2以上)をクリック→選択。黄枠の敵マスをクリック→攻撃。「ターン終了」で番を渡す",
    "盤面: 縦8×横16(128マス) / プレイヤー: 5色 / 初期兵力: 各色100を自陣マスに1〜8でランダム配分(上限8)",
    "攻撃: 上下左右に隣接する敵マスへ。攻撃元は兵力2以上が必要",
    "判定: 双方が兵力の数だけ6面ダイスを振り、合計を比較。同数は攻撃側の負け(同数対決の勝率47.1%)",
    "占領/失敗: 勝てば占領し、そのマスは「攻撃元の兵力−1」。攻撃元は1になる。負けても攻撃元は1、守備側は無傷",
    "増援: ターン終了時、自分のマス数と同じ人数を空きマスに1ずつランダム配置(上限8を超える分は捨てられる)",
    "勝利条件: 自分以外を全滅させる",
]
RULES_Y = PANEL_Y + PANEL_H + 16
RULES_PAD = 16
RULES_TITLE_H = 24
RULES_LINE_H = 20
RULES_H = RULES_PAD + RULES_TITLE_H + len(RULES_LINES) * RULES_LINE_H + RULES_PAD

HEIGHT = RULES_Y + RULES_H + 20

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
        self.font_huge = load_font(40, bold=True)

        self.log_rect = pygame.Rect(0, 0, 0, 0)
        self.end_button = pygame.Rect(WIDTH - 174, 20, 150, 36)
        self.restart_button = pygame.Rect(WIDTH - 174 - 150 - 12, 20, 150, 36)
        self.restart_button_big = None   # ゲーム終了時だけ、盤面中央に大きく出す
        self.confirm_restart = False     # 「最初から」確認ダイアログを表示中か
        self.confirm_yes_button = pygame.Rect(0, 0, 0, 0)
        self.confirm_no_button = pygame.Rect(0, 0, 0, 0)

        self.reset()

    def reset(self):
        """ゲームを最初からやり直す。盤面・CPU・ログ・選択状態を作り直すだけで、
        ウィンドウやフォント、ボタンの位置といった描画まわりは変更しない。"""
        self.game = T.Game()
        self.agents = {p: make_agent(*CPU_PROFILES[p], rng=self.game.rng)
                       for p in range(T.N_PLAYERS) if p != HUMAN}

        self.selected = None      # 選択中の自分のマス (r, c)
        self.logs = []
        self.log_scroll = 0       # 一番下(最新)からさかのぼった行数
        self.log_max_scroll = 0
        self.state = "human" if self.game.current_player == HUMAN else "cpu"
        self.next_cpu_time = 0
        self.confirm_restart = False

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
        if self.confirm_restart:
            if self.confirm_yes_button.collidepoint(pos):
                self.reset()
            elif self.confirm_no_button.collidepoint(pos):
                self.confirm_restart = False
            return
        if self.restart_button.collidepoint(pos):
            self.confirm_restart = True
            return
        if self.game.is_over():
            if self.restart_button_big and self.restart_button_big.collidepoint(pos):
                self.reset()
            return
        if self.state != "human":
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

        # ゲーム中いつでも押せる、最初からやり直すボタン
        pygame.draw.rect(self.screen, (120, 74, 74), self.restart_button, border_radius=8)
        label = self.font.render("最初から", True, TEXT)
        self.screen.blit(label, label.get_rect(center=self.restart_button.center))

    def draw_game_over_overlay(self):
        if not self.game.is_over():
            self.restart_button_big = None
            return

        w = self.game.winner()
        overlay = pygame.Surface((BOARD_W, BOARD_H), pygame.SRCALPHA)
        overlay.fill((0, 0, 0, 175))
        self.screen.blit(overlay, (BOARD_X, BOARD_Y))

        cx, cy = BOARD_X + BOARD_W // 2, BOARD_Y + BOARD_H // 2
        title = self.font_huge.render(f"{NAMES[w]} の勝利！", True, PLAYER_COLORS[w])
        self.screen.blit(title, title.get_rect(center=(cx, cy - 40)))

        self.restart_button_big = pygame.Rect(0, 0, 240, 56)
        self.restart_button_big.center = (cx, cy + 40)
        pygame.draw.rect(self.screen, (120, 74, 74), self.restart_button_big, border_radius=10)
        label = self.font_big.render("もう一度あそぶ", True, TEXT)
        self.screen.blit(label, label.get_rect(center=self.restart_button_big.center))

    def draw_panel(self):
        panel = pygame.Rect(BOARD_X, PANEL_Y, BOARD_W, PANEL_H)
        pygame.draw.rect(self.screen, PANEL_BG, panel, border_radius=10)

        # --- 左：陣地数と兵力 ---
        x, y = panel.x + 18, panel.y + PANEL_TOP_PAD
        self.screen.blit(self.font_small.render("陣地 / 兵力", True, SUB), (x, y))
        y += PANEL_TITLE_H
        total_cells = T.ROWS * T.COLS
        for p in range(T.N_PLAYERS):
            cells = len(self.game.cells_of(p))
            troops = self.game.total_soldiers(p)
            sq = pygame.Rect(x, y + 4, 16, 16)
            pygame.draw.rect(self.screen, PLAYER_COLORS[p], sq, border_radius=4)

            # 文字は縦位置(ベースライン)がフォントによって揺れるので、
            # 色マスの中心に文字の中心を合わせて縦のズレを無くす。
            name = f"{NAMES[p]}{'(あなた)' if p == HUMAN else ''}"
            name_surf = self.font.render(name, True, TEXT)
            self.screen.blit(name_surf, name_surf.get_rect(midleft=(x + 26, sq.centery)))

            if cells == 0:
                txt = self.font.render("脱落", True, SUB)
                self.screen.blit(txt, txt.get_rect(midleft=(x + 120, sq.centery)))
            else:
                stat = f"{cells:>3} マス   兵力 {troops:>3}"
                stat_surf = self.font.render(stat, True, TEXT)
                self.screen.blit(stat_surf, stat_surf.get_rect(midleft=(x + 120, sq.centery)))
                # 支配率のバー
                bar = pygame.Rect(x + 290, 0, 140, 10)
                bar.centery = sq.centery
                pygame.draw.rect(self.screen, (60, 64, 76), bar, border_radius=5)
                fill = pygame.Rect(bar.x, bar.y, int(bar.w * cells / total_cells), 10)
                pygame.draw.rect(self.screen, PLAYER_COLORS[p], fill, border_radius=5)
            y += PANEL_ROW_H

        # --- 右：戦闘ログ（マウスホイールでスクロール可） ---
        lx, ly = panel.x + 470, panel.y + PANEL_TOP_PAD
        self.screen.blit(self.font_small.render("戦闘ログ", True, SUB), (lx, ly))
        ly += PANEL_TITLE_H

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

    def draw_rules(self):
        box = pygame.Rect(BOARD_X, RULES_Y, BOARD_W, RULES_H)
        pygame.draw.rect(self.screen, PANEL_BG, box, border_radius=10)

        x, y = box.x + 18, box.y + RULES_PAD
        self.screen.blit(self.font.render("ルール", True, SUB), (x, y))
        y += RULES_TITLE_H
        for line in RULES_LINES:
            self.screen.blit(self.font_small.render(line, True, TEXT), (x, y))
            y += RULES_LINE_H

    def draw_confirm_dialog(self):
        if not self.confirm_restart:
            return

        overlay = pygame.Surface((WIDTH, HEIGHT), pygame.SRCALPHA)
        overlay.fill((0, 0, 0, 140))
        self.screen.blit(overlay, (0, 0))

        box = pygame.Rect(0, 0, 360, 150)
        box.center = (WIDTH // 2, HEIGHT // 2)
        pygame.draw.rect(self.screen, PANEL_BG, box, border_radius=12)
        pygame.draw.rect(self.screen, (90, 96, 112), box, 2, border_radius=12)

        msg = self.font_big.render("最初からやり直しますか？", True, TEXT)
        self.screen.blit(msg, msg.get_rect(center=(box.centerx, box.y + 46)))

        self.confirm_yes_button = pygame.Rect(0, 0, 120, 44)
        self.confirm_yes_button.center = (box.centerx - 74, box.bottom - 44)
        self.confirm_no_button = pygame.Rect(0, 0, 120, 44)
        self.confirm_no_button.center = (box.centerx + 74, box.bottom - 44)

        pygame.draw.rect(self.screen, (96, 140, 100), self.confirm_yes_button, border_radius=8)
        yes_label = self.font.render("はい", True, TEXT)
        self.screen.blit(yes_label, yes_label.get_rect(center=self.confirm_yes_button.center))

        pygame.draw.rect(self.screen, (86, 96, 120), self.confirm_no_button, border_radius=8)
        no_label = self.font.render("いいえ", True, TEXT)
        self.screen.blit(no_label, no_label.get_rect(center=self.confirm_no_button.center))

    async def run(self):
        running = True
        while running:
            for event in pygame.event.get():
                if event.type == pygame.QUIT:
                    running = False
                elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                    self.click(event.pos)
                elif event.type == pygame.MOUSEWHEEL:
                    if not self.confirm_restart and self.log_rect.collidepoint(pygame.mouse.get_pos()):
                        self.log_scroll = max(0, min(self.log_max_scroll,
                                                     self.log_scroll + event.y))

            if (self.state == "cpu" and not self.game.is_over() and not self.confirm_restart
                    and pygame.time.get_ticks() >= self.next_cpu_time):
                self.step_cpu()

            self.screen.fill(BG)
            self.draw_header()
            self.draw_board()
            self.draw_game_over_overlay()
            self.draw_panel()
            self.draw_rules()
            self.draw_confirm_dialog()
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