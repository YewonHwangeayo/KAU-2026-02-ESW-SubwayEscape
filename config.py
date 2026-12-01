"""
이 파일은 공통 상수와 상황 설정을 담당하며, 모듈 로드 및 게임 초기화 때 사용된다.
난이도 시간 딕셔너리와 Scenario 데이터로 정의한다.
수치와 규칙의 수정 위치를 통합하기 위한 구성이다.
"""

from dataclasses import dataclass

WIDTH = HEIGHT = 240
GROUND = 186
PLAYER_WIDTH = 12
PLAYER_HEIGHT = 22
WALK_SPEED = 90
GRAVITY = 600
JUMP_SPEED = 240
MAX_HP = 100
USE_DISTANCE = 24
SPIKE_WIDTH = 26
SPIKE_HEIGHT = 12
SPIKE_PENALTY = 5
HIT_COOLDOWN = 1

# Values are (standard seconds, toilet seconds).
DIFFICULTIES = {"EASY": (90, 60), "NORMAL": (60, 45), "HARD": (30, 30)}


@dataclass(frozen=True)
class Scenario:
    """
    이 클래스는 목표·가시·시설 제한·피해·WC 조건을 담당하며, 상황 정의 및 조회 때 사용된다.
    기본값을 가진 불변 데이터 클래스로 저장한다.
    여섯 상황에서 공통 엔진을 재사용하기 위한 구성이다.
    """
    label: str
    goal: str
    spikes_enabled: bool = True
    elevator_only: bool = False
    stair_damage: int = 0
    escalator_damage: int = 0
    needs_wc: bool = False


SCENARIOS = {
    "normal": Scenario("NORMAL", "Reach the 1F exit."),
    "luggage": Scenario(
        "LUGGAGE", "Stairs cost 30 HP.\nUse escalators or elevators.",
        stair_damage=30,
    ),
    "stroller": Scenario("STROLLER", "Use elevators only.", False, True),
    "senior": Scenario(
        "SENIOR", "Elevators save your health.", stair_damage=30, escalator_damage=5,
    ),
    "limited_mobility": Scenario("LIMITED MOBILITY", "Use elevators only.", False, True),
    "toilet": Scenario("NEED A TOILET", "Visit the B1 WC, then exit on 1F.", needs_wc=True),
}
