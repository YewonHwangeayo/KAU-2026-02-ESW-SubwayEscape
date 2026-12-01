"""
이 파일은 상태·이동·충돌·시설 규칙을 담당하며, 실행 진입점이 갱신을 요청할 때 사용된다.
설정과 맵을 읽고 dt와 입력으로 상태를 변경한다.
LCD 출력과 독립적으로 게임을 진행하고 검증하기 위한 구성이다.
"""

from enum import Enum, auto

from buttons import A, B, CONFIRM, DOWN, LEFT, RIGHT, UP, InputState
from config import (
    DIFFICULTIES, GRAVITY, GROUND, HIT_COOLDOWN, JUMP_SPEED, MAX_HP,
    PLAYER_WIDTH, SCENARIOS, SPIKE_HEIGHT, SPIKE_PENALTY, SPIKE_WIDTH,
    USE_DISTANCE, WALK_SPEED, WIDTH,
)
from levels import SPIKES, STARTS, USE_LABELS, WORLD_WIDTHS, facilities_for


class State(Enum):
    """
    이 클래스는 여덟 진행 상태를 담당하며, 진행 단계를 판단할 때 사용된다.
    Enum과 auto로 이름 있는 상태값을 정의한다.
    입력과 화면이 현재 진행 단계에 맞게 동작하기 위한 구성이다.
    """
    TITLE = auto()
    SCENARIO = auto()
    DIFFICULTY = auto()
    INTRO = auto()
    PLAYING = auto()
    FACILITY_MENU = auto()
    CLEAR = auto()
    GAME_OVER = auto()


class Game:
    """
    이 클래스는 한 판의 전체 상태를 담당하며, 게임 객체 생성부터 결과 화면까지 사용된다.
    위치·체력·시간을 속성으로 보관하고 메서드로 갱신하도록 구성했다.
    게임 규칙을 한 객체에서 일관되게 관리하기 위한 구성이다.
    """
    def __init__(self):
        """
        이 함수는 시작 상태와 기본 메뉴 선택을 담당하며, Game()이 호출될 때 사용된다.
        TITLE과 NORMAL 난이도를 지정하고 _reset_run을 호출한다.
        새 게임의 초기 상태를 준비하기 위한 구성이다.
        """
        self.state = State.TITLE
        self.scenario_index = 0
        self.difficulty_index = 1
        self._reset_run()

    @property
    def scenario(self):
        """
        이 함수는 현재 Scenario를 담당하며, 선택된 상황이 필요할 때 사용된다.
        scenario_index로 SCENARIOS의 값을 조회한다.
        동일한 상황 설정을 모든 처리에서 공유하기 위한 구성이다.
        """
        return tuple(SCENARIOS.values())[self.scenario_index]

    @property
    def difficulty(self):
        """
        이 함수는 난이도 이름을 담당하며, 현재 난이도가 필요할 때 사용된다.
        difficulty_index로 DIFFICULTIES의 키를 조회한다.
        시간과 시설 구성을 선택하기 위한 구성이다.
        """
        return tuple(DIFFICULTIES)[self.difficulty_index]

    @property
    def world_width(self):
        """
        이 함수는 월드 폭을 담당하며, 현재 층의 가로 범위를 구할 때 사용된다.
        floor로 WORLD_WIDTHS를 조회한다.
        이동과 카메라의 범위를 제한하기 위한 구성이다.
        """
        return WORLD_WIDTHS[self.floor]

    @property
    def camera_x(self):
        """
        이 함수는 카메라의 왼쪽 월드 좌표를 담당하며, 월드 좌표를 화면에 배치할 때 사용된다.
        플레이어 중심을 따라가고 min/max로 맵 양끝에서 카메라 범위를 제한한다.
        긴 맵을 240픽셀 화면에서 탐색하기 위한 구성이다.
        """
        return min(max(0, self.player_x - WIDTH / 2), self.world_width - WIDTH)

    @property
    def spikes(self):
        """
        이 함수는 활성 가시 좌표를 담당하며, 현재 층의 가시를 처리할 때 사용된다.
        floor_spikes에서 floor에 해당하는 목록을 반환한다.
        표시와 판정이 같은 장애물 데이터를 사용하기 위한 구성이다.
        """
        return self.floor_spikes[self.floor]

    @property
    def nearby_facility(self):
        """
        이 함수는 가장 가까운 시설을 담당하며, 시설 사용 가능 여부를 확인할 때 사용된다.
        중심 거리 최소값을 찾고 USE_DISTANCE 이내인지 검사한다.
        멀리 떨어진 시설의 사용을 방지하기 위한 구성이다.
        """
        nearest = min(self.facilities[self.floor], key=lambda f: abs(f.x - self.player_x))
        return nearest if abs(nearest.x - self.player_x) <= USE_DISTANCE else None

    @property
    def prompt(self):
        """
        이 함수는 상황에 맞는 안내 문자열을 담당하며, 플레이 화면 생성 때 사용된다.
        임시 메시지·주변 시설·WC·출구·가시를 순서대로 확인한다.
        현재 할 수 있는 행동을 안내하기 위한 구성이다.
        """
        if self.message_time > 0:
            return self.message
        facility = self.nearby_facility
        if facility is not None:
            return f"B: USE {USE_LABELS[facility.kind]}"
        if self.scenario.needs_wc and not self.wc_visited:
            if self.floor == 1:
                return "FIND WC"
            if self.floor == 2:
                return "WC MISSED  /  CHECK EXIT"
        if self.floor == 2:
            return "GO TO EXIT"
        if self.scenario.elevator_only:
            return "FIND AN ELEVATOR"
        if any(abs(x - self.player_x) < 110 for x in self.spikes):
            return "A: JUMP OVER SPIKES"
        return "FIND A WAY UP"

    def _reset_run(self):
        """
        이 함수는 체력·시간·위치·시설·페널티를 담당하며, 새 판을 준비할 때 사용된다.
        선택한 설정으로 초기화하고 비활성 상황의 가시 목록을 비운다.
        이전 판의 상태가 다음 판에 남지 않게 하기 위한 구성이다.
        """
        self.floor = 0
        self.player_x = STARTS[0]
        self.feet_y = GROUND
        self.velocity_y = 0.0
        self.facing = 1
        self.walk_distance = 0.0
        self.hp = MAX_HP
        # 초기화 시 난이도의 (일반, 화장실) 시간 중 needs_wc의 False/True 인덱스를 선택한다.
        self.time_limit = DIFFICULTIES[self.difficulty][self.scenario.needs_wc]
        self.time_left = float(self.time_limit)
        self.elapsed = 0.0
        self.wc_visited = False
        self.facilities = facilities_for(self.difficulty)
        # 초기화 단계에서 데이터를 비워 렌더링과 충돌 검사에 동일한 비활성 규칙을 적용한다.
        self.floor_spikes = SPIKES if self.scenario.spikes_enabled else ((), (), ())
        self.spike_contacts = set()
        self.penalty = self.cooldown = 0.0
        self.selected_facility = None
        self.direction = 0
        self.message = self.failure = ""
        self.message_time = 0.0

    def update(self, dt, input_state=InputState()):
        # Account for wall-clock time using the state active since the last frame.
        """
        이 함수는 경과 시간과 InputState를 담당하며, 매 프레임 갱신 때 사용된다.
        PLAYING 시간을 작은 단계로 처리한 뒤 단발 이벤트를 소비한다.
        프레임 간격을 반영하고 메뉴 상태의 시간을 정지하기 위한 구성이다.
        """
        if self.state is State.PLAYING:
            remaining_dt = max(0, dt)
            movement = int(RIGHT in input_state.held) - int(LEFT in input_state.held)
            while remaining_dt > 0 and self.state is State.PLAYING:
                # 엔진은 긴 프레임도 작은 시간으로 나누어 이동 중 충돌 누락을 줄인다.
                step = min(remaining_dt, 1 / 120)
                self._advance(step, movement)
                remaining_dt -= step

        for button in input_state.pressed:
            previous = self.state
            self._handle_button(button)
            if self.state is not previous:
                break

    def _advance(self, dt, movement):
        """
        이 함수는 타이머·좌표·수직 속도·접촉 목록을 담당하며, 플레이 중 각 물리 계산 단계 사용된다.
        dt 기반 운동과 지면 보정, 접촉 집합 비교를 수행한다.
        안정적으로 이동·점프·페널티를 판정하기 위한 구성이다.
        """
        # 페널티가 이번 계산 중 끝나면 남은 지속 시간만 추가 차감한다.
        extra = min(dt, self.penalty)
        self.elapsed += dt
        self.time_left = max(0, self.time_left - dt - extra)
        self.penalty = max(0, self.penalty - dt)
        self.cooldown = max(0, self.cooldown - dt)
        self.message_time = max(0, self.message_time - dt)
        if self.time_left <= 0:
            self._fail("TIME RAN OUT")
            return

        half_width = PLAYER_WIDTH / 2
        old_x = self.player_x
        self.player_x = min(self.world_width - half_width,
                            max(half_width, old_x + movement * WALK_SPEED * dt))
        if movement:
            self.facing = movement
        walked = abs(self.player_x - old_x)
        self.walk_distance = self.walk_distance + walked if walked else 0.0

        if self.feet_y < GROUND or self.velocity_y < 0:
            self.feet_y += self.velocity_y * dt + 0.5 * GRAVITY * dt ** 2
            self.velocity_y += GRAVITY * dt
            if self.feet_y >= GROUND:
                self.feet_y = GROUND
                self.velocity_y = 0.0

        if self.spikes:
            contacts = {
                x for x in self.spikes
                if abs(self.player_x - x) < half_width + SPIKE_WIDTH / 2
                and self.feet_y > GROUND - SPIKE_HEIGHT
            }
            # 새 접촉만 발동 후보로 삼아 같은 가시 위에서 5초가 계속 갱신되는 것을 막는다.
            if contacts - self.spike_contacts and self.cooldown == 0:
                self.penalty = float(SPIKE_PENALTY)
                self.cooldown = float(HIT_COOLDOWN)
            self.spike_contacts = contacts

    def _handle_button(self, button):
        """
        이 함수는 현재 상태에 따른 버튼 동작을 담당하며, 새 버튼 이벤트를 소비할 때 사용된다.
        상태별 분기로 메뉴·점프·시설·재시작을 처리한다.
        같은 버튼에 단계별 역할을 부여하기 위한 구성이다.
        """
        confirm = button in (A, CONFIRM)
        if self.state is State.TITLE:
            if confirm:
                self.state = State.SCENARIO
        elif self.state is State.SCENARIO:
            self.scenario_index = self._select(button, self.scenario_index, len(SCENARIOS))
            if confirm:
                self.state = State.DIFFICULTY
            elif button == B:
                self.state = State.TITLE
        elif self.state is State.DIFFICULTY:
            self.difficulty_index = self._select(button, self.difficulty_index, len(DIFFICULTIES))
            if confirm:
                self._reset_run()
                self.state = State.INTRO
            elif button == B:
                self.state = State.SCENARIO
        elif self.state is State.INTRO:
            if confirm:
                self.state = State.PLAYING
            elif button == B:
                self.state = State.DIFFICULTY
        elif self.state is State.PLAYING:
            if button == A and self.feet_y == GROUND and self.velocity_y == 0:
                self.velocity_y = -JUMP_SPEED
            elif button == B:
                self._interact()
        elif self.state is State.FACILITY_MENU:
            if button in (UP, DOWN):
                self.direction = int(button == DOWN)
            elif confirm:
                self._use_transport()
            elif button == B:
                self.selected_facility = None
                self.state = State.PLAYING
        elif self.state in (State.CLEAR, State.GAME_OVER):
            if confirm:
                self._reset_run()
                self.state = State.INTRO
            elif button == B:
                self.state = State.SCENARIO

    @staticmethod
    def _select(button, index, count):
        """
        이 함수는 선택 인덱스를 담당하며, 방향 버튼 입력 때 사용된다.
        이전/다음 값을 나머지 연산으로 순환하도록 구성했다.
        목록 끝에서도 연속 선택 가능하게 하기 위한 구성이다.
        """
        if button in (UP, LEFT):
            return (index - 1) % count
        if button in (DOWN, RIGHT):
            return (index + 1) % count
        return index

    def _show(self, message):
        """
        이 함수는 하단 임시 메시지를 담당하며, 안내가 필요할 때 사용된다.
        문자열과 2초 표시 시간을 저장한다.
        실패와 일반 안내를 사용자에게 전달하기 위한 구성이다.
        """
        self.message = message
        self.message_time = 2.0

    def _fail(self, reason):
        """
        이 함수는 실패 사유와 상태를 담당하며, 실패 조건 성립 때 사용된다.
        failure를 저장하고 GAME_OVER로 전환한다.
        결과 화면에 종료 원인을 표시하기 위한 구성이다.
        """
        self.failure = reason
        self.state = State.GAME_OVER

    def _damage(self, amount):
        """
        이 함수는 남은 HP를 담당하며, 체력을 차감할 때 사용된다.
        0 아래로 내려가지 않게 차감하고 0이면 실패하도록 구성했다.
        체력 규칙과 종료 판정을 통합하기 위한 구성이다.
        """
        self.hp = max(0, self.hp - amount)
        if self.hp == 0:
            self._fail("OUT OF HEALTH")

    def _arrive(self, x):
        """
        이 함수는 위치·점프·접촉 상태를 담당하며, 새 위치로 도착할 때 사용된다.
        발을 지면에 고정하고 속도와 접촉 기록을 초기화한다.
        이전 위치의 물리 상태가 도착지에 남지 않게 하기 위한 구성이다.
        """
        self.player_x = x
        self.feet_y = GROUND
        self.velocity_y = self.walk_distance = 0.0
        self.spike_contacts.clear()
        self.message_time = 0.0

    def _interact(self):
        """
        이 함수는 고장·WC·출구·이동 시설을 담당하며, 가까운 때설 이용 때 사용된다.
        시설 종류에 따라 안내를 표시하거나 방문을 기록하고, 성공을 판정하거나 선택 패널을 엽니다.
        시설마다 필요한 동작을 적용하기 위한 구성이다.
        """
        facility = self.nearby_facility
        if facility is None:
            self._show("NO FACILITY NEARBY")
        elif facility.broken:
            self._show("OUT OF SERVICE  /  E/V EAST")
        elif facility.kind == "wc":
            self.wc_visited = True
            self._show("WC VISITED  /  GO TO EXIT")
        elif facility.kind == "wrong_exit":
            self._arrive(STARTS[1])
            self._damage(10 if self.scenario.stair_damage else 0)
            self._show("WRONG EXIT  /  BACK TO START")
        elif facility.kind == "exit":
            if self.scenario.needs_wc and not self.wc_visited:
                self._fail("B1 WC WAS MISSED")
            else:
                self.state = State.CLEAR
        else:
            self.selected_facility = facility
            self.direction = 0
            self.state = State.FACILITY_MENU

    def _use_transport(self):
        """
        이 함수는 방향·시설 제한·체력·층을 담당하며, UP/DOWN을 확정할 때 사용된다.
        금지 조건을 검사하고 피해를 적용한 뒤, 생존한 경우 다음 층의 도착 위치로 이동한다.
        규칙을 만족한 경우에만 층간 이동을 수행하기 위한 구성이다.
        """
        facility = self.selected_facility
        self.selected_facility = None
        if self.direction == 1:
            self._fail("DOWN LEADS AWAY FROM EXIT")
            return
        if self.scenario.elevator_only and facility.kind != "elevator":
            self._fail("ELEVATOR REQUIRED")
            return

        self.state = State.PLAYING
        if facility.kind == "stairs":
            self._damage(self.scenario.stair_damage)
        elif facility.kind == "escalator":
            self._damage(self.scenario.escalator_damage)
        # 시설 피해로 실패한 경우에는 층 이동을 실행하지 않는다.
        if self.state is State.PLAYING:
            self.floor += 1
            self._arrive(facility.arrival_x)
