"""
이 파일은 창 기반 게임 실행을 담당하며, python main.py 직접 실행 때 사용된다.
키보드 입력과 공통 엔진·렌더러를 연결하도록 구성했다.
별도 LCD 없이도 게임 규칙을 확인하기 위한 구성이다.
"""

import tkinter as tk
from time import monotonic

from PIL import ImageTk

from buttons import Keyboard
from config import HEIGHT, WIDTH
from display import render
from game import Game


def main():
    """
    이 함수는 창·이미지 위젯·엔진·키보드를 담당하며, 직접 실행 때 사용된다.
    초기화 후 갱신 콜백과 이벤트 루프를 실행한다.
    창 기반 실행 환경을 제공하기 위한 구성이다.
    """
    root = tk.Tk()
    root.title("Subway Escape")
    root.geometry(f"{WIDTH}x{HEIGHT}")
    root.resizable(False, False)

    label = tk.Label(root, borderwidth=0, highlightthickness=0)
    label.pack(fill="both", expand=True)
    root.after_idle(root.focus_set)
    label.bind("<Button-1>", lambda _event: root.focus_set())

    game = Game()
    keyboard = Keyboard(root)
    previous = monotonic()

    def update_screen():
        """
        이 함수는 입력·게임 상태·표시 이미지를 담당하며, 첫 호출 및 예약된 갱신 때 사용된다.
        monotonic 차이로 갱신하고 ImageTk 변환 후 33ms 뒤 재예약한다.
        실제 경과 시간을 적용하면서 화면을 갱신하기 위한 구성이다.
        """
        nonlocal previous
        now = monotonic()
        game.update(now - previous, keyboard.snapshot())
        previous = now
        photo = ImageTk.PhotoImage(render(game), master=root)
        label.configure(image=photo)
        label.image = photo
        root.after(33, update_screen)

    update_screen()
    root.mainloop()


if __name__ == "__main__":
    main()
