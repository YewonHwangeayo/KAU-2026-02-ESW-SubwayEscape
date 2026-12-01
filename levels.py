"""
이 파일은 맵 크기·가시·시설 연결을 담당하며, 층 데이터를 사용할 때 사용된다.
월드 좌표와 시설 데이터로 정의한다.
맵 구성과 규칙 계산을 분리하기 위한 구성이다.
"""

from dataclasses import dataclass

FLOORS = ("B2", "B1", "1F")
WORLD_WIDTHS = (960, 960, 480)
STARTS = (50, 50, 50)
SPIKES = ((160, 420, 650), (140, 450, 700), (270,))
FACILITY_LABELS = {
    "stairs": "STAIR", "escalator": "ESC UP", "elevator": "E/V",
    "wc": "WC", "wrong_exit": "WRONG EXIT", "exit": "EXIT",
}
USE_LABELS = {
    **FACILITY_LABELS, "stairs": "STAIRS", "escalator": "ESCALATOR",
    "elevator": "ELEVATOR",
}


@dataclass(frozen=True)
class Facility:
    """
    이 클래스는 종류·위치·도착 좌표·고장 여부를 담당하며, 시설 정의 및 사용 때 사용된다.
    불변 데이터 클래스로 속성을 저장한다.
    같은 시설 정보를 판정과 렌더링에서 공유하기 위한 구성이다.
    """
    kind: str
    x: int
    arrival_x: int | None = None
    broken: bool = False


BASE_FACILITIES = (
    (Facility("stairs", 260, 220), Facility("escalator", 490, 520)),
    (
        Facility("stairs", 220, 82), Facility("wc", 320),
        Facility("escalator", 520, 120), Facility("wrong_exit", 620),
    ),
    (Facility("exit", 430),),
)


def facilities_for(difficulty):
    # The alternate car serves both underground floors independently.
    """
    이 함수는 층별 시설 목록을 담당하며, 난이도 확정 또는 재시작 때 사용된다.
    기본 시설에 난이도별 엘리베이터와 대체 시설을 결합한다.
    고장 이벤트에서도 완주 경로를 유지하기 위한 구성이다.
    """
    return (
        BASE_FACILITIES[0] + (
            Facility("elevator", 760, 760, broken=difficulty != "EASY"),
            Facility("elevator", 870, 870),
        ),
        BASE_FACILITIES[1] + (
            Facility("elevator", 760, 184), Facility("elevator", 870, 222),
        ),
        BASE_FACILITIES[2],
    )
