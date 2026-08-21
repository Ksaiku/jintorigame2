"""
tools/build_web.py  ---  ブラウザ版をビルドする

pygbag は「指定したフォルダの中身」を丸ごとWeb用に固める。
このプロジェクトをそのまま渡すと、checkpoint.json や best_weights.json、
train_log.csv といった公開したくないファイルまで一緒にWebへ載ってしまう。
（.gitignore はGitにしか効かないので、この経路は素通りしてしまう）

そこで、まっさらな作業場に「ブラウザ版に必要なファイルだけ」をコピーし、
そこでビルドする。こうすれば、載せるつもりのないファイルは物理的に混ざらない。

使い方:
    python tools/build_web.py

    docs/ に出力される。GitHub Pages はこの docs/ を公開する設定にしてある。

出来たものを手元で確認したいときは:
    python -m pygbag main.py
    → http://localhost:8000 が開く（この場合はビルドせず直接動かす）
"""

import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
DOCS = os.path.join(ROOT, "docs")

# ブラウザ版に載せるファイル。ここに書いたものだけが公開される。
# （train.py と arena.py は学習・検証用でブラウザでは動かさないため入れない）
WEB_FILES = [
    "main.py",         # 入口
    "gui.py",          # 画面
    "territory.py",    # ルール
    "probability.py",  # 勝率表
    "evaluation.py",   # 評価関数
    "agents.py",       # CPUの思考
]
WEB_DIRS = [
    "assets",          # 日本語フォント
]

APP_NAME = "jintorigame2"   # 出力される .apk のファイル名になる
TITLE = "陣取りゲーム"


def stage(tmp):
    """作業場に、必要なファイルだけをコピーする"""
    for name in WEB_FILES:
        src = os.path.join(ROOT, name)
        if not os.path.exists(src):
            sys.exit(f"エラー: {name} が見つかりません")
        shutil.copy2(src, os.path.join(tmp, name))
    for name in WEB_DIRS:
        src = os.path.join(ROOT, name)
        if not os.path.isdir(src):
            sys.exit(f"エラー: {name}/ が見つかりません")
        shutil.copytree(src, os.path.join(tmp, name))
    print(f"作業場に {len(WEB_FILES)} ファイル + {len(WEB_DIRS)} フォルダを用意しました")


# pygbag が生成する index.html には、読み込み中の合図が「小さな緑の箱」しか無く、
# 見落としやすい。また、何らかの理由で読み込みが長引いた／止まった場合に、
# 利用者へ何も知らせる仕組みが無い（見た目には"灰色の画面"にしか見えない）。
# そこで、生成された index.html に軽い上書きを後付けする。
# pygbag本体は一切書き換えない（次回ビルドでも毎回この関数が当て直す）。
LOADING_PATCH = r"""
<style>
  #infobox {
    font-size: 16px !important;
    line-height: 1.6 !important;
    padding: 20px 28px !important;
    border-radius: 10px !important;
    box-shadow: 0 4px 24px rgba(0,0,0,.35);
    white-space: pre-line;
  }
</style>
<script>
(function () {
  function ready(fn) {
    if (document.readyState !== "loading") fn();
    else document.addEventListener("DOMContentLoaded", fn);
  }
  ready(function () {
    var ib = document.getElementById("infobox");
    if (!ib) return;
    ib.innerText = "読み込み中…\n初回は数十秒かかることがあります";

    // 20秒たっても盤面(#box)が現れない場合だけ、追加の案内を出す。
    // (成功時は #box の hidden が false になるので、このタイマーは何もしない)
    setTimeout(function () {
      var box = document.getElementById("box");
      if (box && box.hidden) {
        ib.innerText =
          "読み込みに時間がかかっています\n" +
          "回線が遅い場合、数十秒〜数分かかることがあります\n" +
          "しばらく待っても変わらない場合は、\n" +
          "F12キー→Consoleタブのエラー内容を確認してください";
      }
    }, 20000);
  });
})();
</script>
"""


def patch_loading_message(html_path):
    with open(html_path, encoding="utf-8") as f:
        html = f.read()
    marker = "</body>"
    if marker not in html:
        print("警告: </body> が見つからず、読み込み表示の改善を適用できませんでした")
        return
    html = html.replace(marker, LOADING_PATCH + marker, 1)
    with open(html_path, "w", encoding="utf-8", newline="\n") as f:
        f.write(html)
    print("index.html: 読み込み表示をわかりやすく調整しました")


def main():
    # 作業場の「フォルダ名」が、そのまま出力される .apk の名前になる。
    # 毎回ランダムな名前だとビルドのたびにファイル名が変わって差分が汚れるので、
    # 固定名のフォルダを使う。
    tmp = os.path.join(tempfile.gettempdir(), APP_NAME)
    if os.path.isdir(tmp):
        shutil.rmtree(tmp)
    os.makedirs(tmp)
    try:
        stage(tmp)

        cmd = [sys.executable, "-m", "pygbag", "--build",
               "--title", TITLE,
               # 0 にすると「クリックして開始」の画面を挟まず自動で始まる。
               # 音を鳴らすゲームでは 1 のままにする必要があるが、
               # このゲームは無音なので 0 にして待ち画面を省いている。
               "--ume_block", "0",
               os.path.join(tmp, "main.py")]

        # pygbag は .py を「OSの標準文字コード」で読む。日本語版Windowsでは
        # それが cp932 になるため、UTF-8で書かれた日本語コメントで落ちる。
        # PYTHONUTF8=1 を渡して、UTF-8で読むように指示する。
        env = dict(os.environ, PYTHONUTF8="1")

        print("ビルド中… (初回はブラウザ用のひな形を取得するため時間がかかります)")
        result = subprocess.run(cmd, cwd=tmp, env=env)
        if result.returncode != 0:
            sys.exit(f"pygbag が失敗しました (終了コード {result.returncode})")

        out = os.path.join(tmp, "build", "web")
        if not os.path.isdir(out):
            sys.exit("ビルド結果 build/web が見つかりません")

        if os.path.isdir(DOCS):
            shutil.rmtree(DOCS)
        shutil.copytree(out, DOCS)
        patch_loading_message(os.path.join(DOCS, "index.html"))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    # GitHub Pages に「これは普通の静的サイトなので加工しないで」と伝える目印。
    # これが無いと、アンダースコアで始まるファイルが無視されることがある。
    open(os.path.join(DOCS, ".nojekyll"), "w").close()

    total = 0
    print("\n出力: docs/")
    for dirpath, _, names in os.walk(DOCS):
        for n in sorted(names):
            path = os.path.join(dirpath, n)
            size = os.path.getsize(path)
            total += size
            rel = os.path.relpath(path, DOCS)
            print(f"   {size / 1024:>9,.0f} KB  {rel}")
    print(f"   {'-' * 9}")
    print(f"   {total / 1024:>9,.0f} KB  合計")


if __name__ == "__main__":
    sys.exit(main())
