"""
이 파일은 논리 버튼과 InputState를 담당하며, 실행 루프가 입력을 수집할 때 사용된다.
지속 입력과 새 입력을 구분하는 형식 및 키보드 어댑터를 제공한다.
장치가 달라도 게임에 같은 입력 형식 전달하기 위한 구성이다.
"""

from dataclasses import dataclass

LEFT, RIGHT, UP, DOWN, A, B = "left", "right", "up", "down", "a", "b"
CONFIRM = "confirm"


@dataclass(frozen=True)
class InputState:
    """
    이 클래스는 held와 pressed를 담당하며, 한 프레임의 입력 전달 때 사용된다.
    불변 데이터 클래스에 누른 상태와 단발 이벤트를 저장한다.
    연속 이동과 단발 행동을 구분하기 위한 구성이다.
    """
    held: frozenset[str] = frozenset()
    pressed: tuple[str, ...] = ()


KEYS = {
    "left": LEFT, "right": RIGHT, "up": UP, "down": DOWN,
    "a": A, "space": A, "b": B, "escape": B, "return": CONFIRM,
    "kp_enter": CONFIRM,
}


class Keyboard:
    """
    이 클래스는 키 눌림·해제·포커스 이벤트를 담당하며, 키보드 어댑터 생성 때 사용된다.
    창 이벤트를 논리 버튼 상태로 변환하도록 구성했다.
    키보드로 공통 게임 규칙을 실행하기 위한 구성이다.
    """
    def __init__(self, window):
        """
        이 함수는 입력 집합·이벤트·해제 예약을 담당하며, 창과 연결할 때 사용된다.
        초기 자료구조를 만들고 창 이벤트를 연결한다.
        프레임별 입력 수집을 준비하기 위한 구성이다.
        """
        self.window = window
        self.down = set()
        self.events = []
        self.releases = {}
        window.bind("<KeyPress>", self._press)
        window.bind("<KeyRelease>", self._release)
        window.bind("<FocusOut>", self._clear)

    def _press(self, event):
        """
        이 함수는 키와 새 입력 목록을 담당하며, 키 누름 이벤트 때 사용된다.
        논리 키로 변환하고 중복 누름·별칭 입력을 검사한다.
        한 번 누른 동작이 반복 이벤트로 중복 실행되는 것을 줄이기 위한 구성이다.
        """
        key = event.keysym.lower()
        button = KEYS.get(key)
        if button is None:
            return
        if key in self.releases:
            self.window.after_cancel(self.releases.pop(key))
        if key not in self.down:
            if all(KEYS[held] != button for held in self.down):
                self.events.append(button)
            self.down.add(key)
        return "break"

    def _release(self, event):
        """
        이 함수는 누름 상태 해제를 담당하며, 키 해제 이벤트 때 사용된다.
        after_idle로 실제 해제 처리를 예약한다.
        키 반복이 생성한 해제/누름 쌍을 합칠 기회를 제공하기 위한 구성이다.
        """
        key = event.keysym.lower()
        if key in self.down and key not in self.releases:
            # Coalesce synthetic release/press pairs from key repeat.
            self.releases[key] = self.window.after_idle(self._finish_release, key)

    def _finish_release(self, key):
        """
        이 함수는 해제한 키를 담당하며, 이벤트 큐가 유휴 상태일 때 사용된다.
        해제 예약과 down 집합에서 제거한다.
        다음 키 누름을 새 이벤트로 인식하기 위한 구성이다.
        """
        self.releases.pop(key)
        self.down.discard(key)

    def _clear(self, _event):
        """
        이 함수는 모든 키와 예약 이벤트를 담당하며, 창 포커스 상실 때 사용된다.
        콜백을 취소한 후 집합과 목록을 비운다.
        포커스 이동 후에도 계속 움직이는 현상을 방지하기 위한 구성이다.
        """
        for callback in self.releases.values():
            self.window.after_cancel(callback)
        self.releases.clear()
        self.down.clear()
        self.events.clear()

    def snapshot(self):
        """
        이 함수는 현재 입력 스냅샷을 담당하며, 게임 갱신 전 사용된다.
        논리 버튼 집합과 이벤트 튜플을 반환하고 이벤트만 비운다.
        단발 이벤트는 한 번 전달하고 지속 입력은 유지하기 위한 구성이다.
        """
        state = InputState(frozenset(KEYS[key] for key in self.down), tuple(self.events))
        self.events.clear()
        return state
