"""
main.py  ---  ブラウザ版(pygbag)の入口

pygbag には「main.py を実行する」という決まりがあるため、その受け口として置いてある。
中身は gui.py を呼ぶだけで、ゲーム本体はこれまで通り gui.py にある。

PC版:        python gui.py         （これまで通り。変わらず動く）
ブラウザ版:  python -m pygbag --build main.py
             → build/web/ にブラウザ用一式が出力される
"""

import asyncio

import pygame


async def wait_for_pygame(timeout=15.0):
    """pygame の実体(ブラウザではWebAssembly版)が使えるようになるまで待つ。

    ブラウザ上では pygame 本体の読み込みが main.py の実行と並行して
    バックグラウンドで進む。読み込みが終わる前に pygame.init() を呼ぶと
    "module 'pygame' has no attribute 'init'" になる。
    PC版では import した時点で pygame は完全に読み込まれているため、
    このループは1回も待たずに即抜ける。
    """
    waited = 0.0
    while not hasattr(pygame, "init"):
        await asyncio.sleep(0.1)
        waited += 0.1
        if waited >= timeout:
            raise RuntimeError("pygame の読み込みがタイムアウトしました")


async def main():
    await wait_for_pygame()
    from gui import App
    await App().run()


asyncio.run(main())
