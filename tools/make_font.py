"""
tools/make_font.py  ---  ブラウザ版に同梱する日本語フォントを作る

ブラウザにはメイリオなどの日本語フォントが無いため、フォントを同梱しないと
画面の文字がすべて豆腐（□）になる。ただし日本語フォントは丸ごとだと9MB以上あり、
そのまま入れると読み込みが重い。

そこで「実際に使う文字だけ」を抜き出した軽量版を作る。

使い方:
    python tools/make_font.py

    assets/NotoSansJP-game.ttf が生成される。
    画面に新しい漢字を追加してフォントに無い文字が出た場合は、
    下の EXTRA_CHARS に足してから、もう一度これを実行する。
"""

import os
import re
import sys
import tempfile
import urllib.request

from fontTools.ttLib import TTFont
from fontTools.varLib import instancer
from fontTools.subset import Subsetter, Options

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
ASSETS = os.path.join(ROOT, "assets")
OUT = os.path.join(ASSETS, "NotoSansJP-game.ttf")

# 元フォント: Noto Sans JP (SIL Open Font License 1.1 / 再配布可)
SRC_URL = ("https://github.com/google/fonts/raw/main/ofl/notosansjp/"
           "NotoSansJP%5Bwght%5D.ttf")
# 元フォントは9MBあるので、プロジェクトの外(一時フォルダ)に置いておく。
# リポジトリを汚さず、ブラウザ版のビルドにも紛れ込まない。
SRC_CACHE = os.path.join(tempfile.gettempdir(), "NotoSansJP-source.ttf")

# 可変フォントの太さ。既定値は Thin(100) で細すぎるので Medium(500) に固定する
WEIGHT = 500

# 画面に出る可能性のある文字を、コードから自動で集めきれない分だけ手で足す。
# （UIの文言を増やすときは、ここに使う漢字を足してから再実行する）
EXTRA_CHARS = (
    "0123456789"
    "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
    "abcdefghijklmnopqrstuvwxyz"
    " !\"#$%&'()*+,-./:;<=>?@[\\]^_`{|}~"
    "、。，．・：；？！゛゜〜ー―－—…‥「」『』（）［］｛｝　"
    "○●△▲×÷＋－＝→←↑↓★☆■□"
    "あいうえおかきくけこさしすせそたちつてとなにぬねのはひふへほまみむめも"
    "やゆよらりるれろわをんがぎぐげござじずぜぞだぢづでどばびぶべぼぱぴぷぺぽ"
    "ぁぃぅぇぉっゃゅょゎ"
    "アイウエオカキクケコサシスセソタチツテトナニヌネノハヒフヘホマミムメモ"
    "ヤユヨラリルレロワヲンガギグゲゴザジズゼゾダヂヅデドバビブベボパピプペポ"
    "ァィゥェォッャュョヴ"
    # 今後UIに足しそうな語
    "陣取兵士力攻撃防御勝敗者終了開始再戦設定難易度初級中上級"
    "選択解除操作説明表示非表示音対戦人数記録履歴確率統計"
    "回目手番残占領失敗成功増援配置最大最小合計平均"
    "自分相手味方敵味方色赤青緑橙紫黄白黒"
    "現在状態進行待機思考完了戻進次前後左右上下"
)


def collect_chars():
    """プロジェクトの .py に書かれた文字列リテラルから、使う文字を集める"""
    chars = set(EXTRA_CHARS)
    for name in os.listdir(ROOT):
        if not name.endswith(".py"):
            continue
        with open(os.path.join(ROOT, name), encoding="utf-8") as f:
            src = f.read()
        # 文字列リテラルらしき部分をざっくり拾う（多めに拾って構わない）
        for lit in re.findall(r'"[^"\n]*"|\'[^\'\n]*\'', src):
            chars.update(lit)
    chars.discard("\n")
    return chars


def main():
    if not os.path.exists(SRC_CACHE):
        print(f"元フォントを取得中… ({SRC_URL})")
        urllib.request.urlretrieve(SRC_URL, SRC_CACHE)
    src_mb = os.path.getsize(SRC_CACHE) / 1024 / 1024
    print(f"元フォント: {src_mb:.1f} MB")

    font = TTFont(SRC_CACHE)

    # 1) 可変フォントの太さを固定して、普通の静的フォントにする
    font = instancer.instantiateVariableFont(font, {"wght": WEIGHT})

    # 2) 使う文字だけ残す
    chars = collect_chars()
    available = set(font.getBestCmap())
    keep = {c for c in chars if ord(c) in available}
    missing = sorted(c for c in chars if ord(c) not in available)
    if missing:
        print(f"※ 元フォントに無い文字（除外）: {''.join(missing)}")

    opts = Options()
    opts.layout_features = ["*"]
    opts.name_IDs = ["*"]
    opts.notdef_outline = True
    sub = Subsetter(options=opts)
    sub.populate(text="".join(sorted(keep)))
    sub.subset(font)

    os.makedirs(ASSETS, exist_ok=True)
    font.save(OUT)

    out_kb = os.path.getsize(OUT) / 1024
    print(f"収録文字数: {len(keep)}")
    print(f"出力: {os.path.relpath(OUT, ROOT)}  ({out_kb:.0f} KB)")
    print(f"削減率: {src_mb * 1024 / out_kb:.0f} 分の 1")


if __name__ == "__main__":
    sys.exit(main())
