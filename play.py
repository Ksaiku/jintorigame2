"""
play.py  ---  ターミナルで遊ぶための「操作・表示部分」

あなた = プレイヤー A（0番）。B〜E はとりあえずランダムに動くCPU。
実行:  python play.py
"""

import territory as T

NAMES = "ABCDE"


def show(game):
    print()
    print("    " + " ".join(f"{c:>2}" for c in range(T.COLS)))
    print("   +" + "---" * T.COLS)
    for r in range(T.ROWS):
        row = []
        for c in range(T.COLS):
            row.append(f"{NAMES[game.owner[r][c]]}{game.soldiers[r][c]}")
        print(f"{r:>2} |" + " ".join(row))
    print()
    for p in range(T.N_PLAYERS):
        cells = len(game.cells_of(p))
        mark = " <- あなた" if p == 0 else ""
        status = "脱落" if cells == 0 else f"マス{cells:>3}  兵士{game.total_soldiers(p):>3}"
        print(f"  {NAMES[p]}: {status}{mark}")


def describe(res):
    r = "勝ち！占領" if res["win"] else "負け"
    return (f"{NAMES[res['player']]}: {res['from']} -> {res['to']}  "
            f"({res['atk_n']}個振って{res['atk_roll']} vs {res['def_n']}個振って{res['def_roll']}) {r}")


def human_turn(game):
    while True:
        show(game)
        moves = game.legal_moves()
        if not moves:
            print("攻撃できる手がありません。ターンを終了します。")
            return
        print("攻撃する場合: 「元の行 元の列 先の行 先の列」 例) 3 5 3 6")
        print("ターン終了: e / 終了: q")
        s = input("> ").strip()
        if s == "q":
            raise SystemExit
        if s == "e" or s == "":
            return
        try:
            a, b, c, d = (int(x) for x in s.split())
            res = game.attack((a, b), (c, d))
            print(describe(res))
        except ValueError as e:
            print(f"入力エラー: {e}")


def cpu_turn(game):
    p = game.current_player
    print(f"\n--- CPU {NAMES[p]} のターン ---")
    while True:
        moves = game.legal_moves()
        if not moves:
            break
        # とりあえずランダム。ここを賢くしていくのが次のステップ
        frm, to = game.rng.choice(moves)
        # 明らかに損な手（自分より相手が多い）は避ける、程度の最低限のルール
        if game.soldiers[frm[0]][frm[1]] <= game.soldiers[to[0]][to[1]]:
            better = [m for m in moves
                      if game.soldiers[m[0][0]][m[0][1]] > game.soldiers[m[1][0]][m[1][1]]]
            if not better:
                break
            frm, to = game.rng.choice(better)
        res = game.attack(frm, to)
        print("  " + describe(res))


def main():
    game = T.Game()
    while not game.is_over():
        if game.current_player == 0:
            human_turn(game)
        else:
            cpu_turn(game)
        placed = game.end_turn()
        print(f"（増援 {placed}）")
    show(game)
    print(f"\n=== 勝者: {NAMES[game.winner()]} ===")


if __name__ == "__main__":
    main()