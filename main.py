"""
main.py  ---  ブラウザ版(pygbag)の入口

pygbag には「main.py を実行する」という決まりがあるため、その受け口として置いてある。
中身は gui.py を呼ぶだけで、ゲーム本体はこれまで通り gui.py にある。

PC版:        python gui.py         （これまで通り。変わらず動く）
ブラウザ版:  python -m pygbag --build main.py
             → build/web/ にブラウザ用一式が出力される
"""

import asyncio

from gui import App

asyncio.run(App().run())
