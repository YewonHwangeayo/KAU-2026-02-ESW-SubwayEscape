"""
이 파일은 ST7789 LCD와 GPIO 입력을 담당하며, python pi_main.py 실행 때 사용된다.
spidev·digitalio로 초기화하고 게임 루프와 자원 정리를 수행한다.
실습 보드에서 게임 화면과 버튼을 연결하기 위한 구성이다.
"""

import argparse
from contextlib import ExitStack
import errno
import logging
import re
from pathlib import Path
import signal
import subprocess
from threading import Lock
from time import monotonic, sleep

import config
from buttons import A, B, DOWN, LEFT, RIGHT, UP, InputState
from config import HEIGHT, WIDTH
from display import render
from game import Game, State

LOG = logging.getLogger(__name__)
BUTTONS = (LEFT, RIGHT, UP, DOWN, A, B)
DEFAULT_PINS = {
    "cs": "CE0", "dc": "D25", "reset": "D24", "backlight": "D26",
    LEFT: "D27", RIGHT: "D23", UP: "D17", DOWN: "D22",
    A: "D5", B: "D6", "c": "D4",
}


class KernelSPI:
    """
    이 클래스는 커널 SPI 통신을 담당하며, LCD 데이터 전송 때 사용된다.
    필요한 SPI 메서드를 spidev에 연결하고 CE0 제어를 커널에 맡긴다.
    GPIO8 중복 요청으로 인한 충돌 경로를 제거하기 위한 구성이다.
    """

    def __init__(self, stack):
        """
        이 함수는 /dev/spidev0.0를 담당하며, LCD용 SPI 준비 때 사용된다.
        close를 먼저 등록하고 SPI0 CE0를 열어 CS가 LOW일 때 활성화되도록 설정한다.
        초기화 오류에서도 SPI 정리를 수행하기 위한 구성이다.
        """
        import spidev

        self.lock = Lock()
        self.device = spidev.SpiDev()
        stack.callback(self.device.close)
        LOG.info("SPI opening /dev/spidev0.0; kernel CE0/GPIO8")
        self.device.open(0, 0)
        # 전송할 때 커널이 GPIO8을 CS로 구동한다. DigitalInOut으로 이 핀을 요청하지 않는다.
        self.device.no_cs = False
        self.device.cshigh = False

    def try_lock(self):
        """
        이 함수는 동일 객체의 스레드 잠금을 담당하며, 전송 시작 전 사용된다.
        비차단 Lock.acquire로 획득 여부를 반환한다.
        같은 객체에서 전송 설정과 데이터를 함께 보호하기 위한 구성이다.
        """
        return self.lock.acquire(blocking=False)

    def unlock(self):
        """
        이 함수는 SPI 잠금을 담당하며, 전송 종료 후 사용된다.
        Lock.release를 호출한다.
        다음 전송이 잠금을 획득하기 위한 구성이다.
        """
        self.lock.release()

    def configure(self, *, baudrate, polarity=0, phase=0, bits=8):
        """
        이 함수는 속도·모드·비트 수를 담당하며, 전송을 시작할 때 사용된다.
        극성과 위상을 비트 조합하여 spidev 속성을 설정한다.
        LCD가 요구한 SPI 형식으로 전송하기 위한 구성이다.
        """
        self.device.max_speed_hz = baudrate
        self.device.mode = (polarity << 1) | phase
        self.device.bits_per_word = bits

    def write(self, buffer, *, start=0, end=None):
        """
        이 함수는 바이트 버퍼의 선택 범위를 담당하며, 명령 또는 픽셀 전송 때 사용된다.
        memoryview로 범위를 잡고 writebytes2를 호출한다.
        커널 CS를 사용해 LCD 데이터를 전송하기 위한 구성이다.
        """
        data = memoryview(buffer)[start:end]
        if data:
            self.device.writebytes2(data)


def parse_args(argv=None):
    """
    이 함수는 모드·핀·LCD 옵션을 담당하며, 하드웨어를 열기 전 사용된다.
    argparse로 읽고 CE0/D8 별칭과 예약 핀까지 검사한다.
    잘못된 배선 설정과 중복 할당을 조기에 차단하기 위한 구성이다.
    """
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=("game", "lcd-test", "buttons-test", "diagnose"),
                        default="game")
    for name, default in DEFAULT_PINS.items():
        parser.add_argument(f"--{name}", default=default, help=f"board pin (default {default})")
    parser.add_argument("--x-offset", type=int, default=0)
    parser.add_argument("--y-offset", type=int, default=80)
    # Classroom Joystick.py display settings.
    parser.add_argument("--rotation", type=int, choices=(0, 90, 180, 270), default=180)
    parser.add_argument("--baudrate", type=int, default=24000000)
    parser.add_argument("--seconds", type=float, default=0,
                        help="test duration; 0 runs until Ctrl-C")
    args = parser.parse_args(argv)
    for key in DEFAULT_PINS:
        name = getattr(args, key)
        if name != "CE0" and not re.fullmatch(r"D(?:[0-9]|[12][0-9])", name):
            parser.error(f"invalid board pin for {key}: {name}")
    normalized = [8 if getattr(args, key) in ("CE0", "D8")
                  else int(getattr(args, key).removeprefix("D"))
                  for key in DEFAULT_PINS]
    if len(set(normalized)) != len(normalized):
        parser.error("GPIO assignments overlap (CE0 and D8 are the same pin)")
    if args.cs not in ("CE0", "D8"):
        parser.error("kernel CS uses CE0/GPIO8; keep --cs CE0")
    if set(normalized) & {7, 9, 10, 11}:
        parser.error("GPIO7/9/10/11 are reserved for the enabled SPI0 interface")
    if args.baudrate is not None and args.baudrate <= 0:
        parser.error("--baudrate must be positive")
    if args.seconds < 0:
        parser.error("--seconds must be nonnegative")
    return args


def diagnose():
    """
    이 함수는 GPIO 점유와 SPI 설정을 담당하며, --mode diagnose 실행 때 사용된다.
    읽기 명령을 제한 시간 내 실행하고 결과를 로그에 기록한다.
    자원을 추가 요청하기 전 점유 원인을 조사하기 위한 구성이다.
    """
    commands = (
        ["gpioinfo"],
        ["pinctrl", "get", "8"],
        ["fuser", "-v", "/dev/spidev0.0"],
        ["pgrep", "-af", "python|jupyter"],
    )
    for command in commands:
        LOG.info("diagnostic command: %s", " ".join(command))
        try:
            result = subprocess.run(command, capture_output=True, text=True, timeout=5)
            LOG.info("exit=%s\n%s%s", result.returncode, result.stdout, result.stderr)
        except (OSError, subprocess.TimeoutExpired) as exc:
            LOG.warning("%s", exc)
    path = Path("/boot/firmware/config.txt")
    if path.exists():
        LOG.info("SPI config lines\n%s", "\n".join(
            line for line in path.read_text().splitlines()
            if "spi" in line.lower()
        ))


def request_gpio(stack, board, digitalio, role, name, *, output=None):
    """
    이 함수는 지정 핀의 입출력 포트를 담당하며, 역할별 GPIO 요청 때 사용된다.
    요청과 EBUSY 오류를 로그로 기록하고, deinit 정리를 등록한 뒤 입출력 모드를 설정한다.
    오류 위치를 식별하고 획득한 핀을 정리하기 위한 구성이다.
    """
    pin = getattr(board, name)
    LOG.info("GPIO requesting %s = board.%s (%s)", role, name, pin)
    try:
        port = digitalio.DigitalInOut(pin)
    except OSError as exc:
        if exc.errno == errno.EBUSY:
            LOG.error("GPIO busy: %s=%s. Run --mode diagnose to inspect consumers.", role, name)
        raise
    stack.callback(port.deinit)
    if output is None:
        # Classroom board uses input wiring as defined in Joystick.py.
        port.switch_to_input()
    else:
        port.switch_to_output(value=output)
    LOG.info("GPIO ready: %s=%s", role, name)
    return port


def turn_off(port):
    """
    이 함수는 백라이트 출력을 담당하며, 종료 또는 초기화 실패 때 사용된다.
    포트를 LOW로 변경한다.
    핀 해제 전에 백라이트를 끄기 위한 구성이다.
    """
    port.value = False
    LOG.info("Backlight off")


def open_hardware(stack, args):
    """
    이 함수는 SPI·LCD·GPIO를 담당하며, 게임 또는 장치 테스트 때작 때 사용된다.
    모드에 필요한 장치만 열고 회전·오프셋·속도를 적용한다.
    장치별 테스트를 분리하고 LCD 출력을 준비하기 위한 구성이다.
    """
    import board
    import digitalio

    gpio = {}
    lcd = None
    if args.mode != "buttons-test":
        from adafruit_rgb_display import st7789

        spi = KernelSPI(stack)
        for role in ("dc", "reset", "backlight"):
            gpio[role] = request_gpio(
                stack, board, digitalio, role, getattr(args, role), output=False
            )
        stack.callback(turn_off, gpio["backlight"])
        LOG.info("LCD %dx%d rotation=%d offset=(%d,%d) baudrate=%d; cs=None/kernel CE0",
                 WIDTH, HEIGHT, args.rotation, args.x_offset, args.y_offset, args.baudrate)
        lcd = st7789.ST7789(
            spi, cs=None, dc=gpio["dc"], rst=gpio["reset"],
            width=WIDTH, height=HEIGHT, rotation=args.rotation,
            x_offset=args.x_offset, y_offset=args.y_offset, baudrate=args.baudrate,
        )
        # Backlight stays off until a complete first frame has been written.
    if args.mode != "lcd-test":
        for role in (*BUTTONS, "c"):
            gpio[role] = request_gpio(stack, board, digitalio, role, getattr(args, role))
    return lcd, gpio


def lcd_test_frame():
    """
    이 함수는 240×240 RGB 이미지를 담당하며, 첫 테스트 프레임 생성 때 사용된다.
    빨강·초록·파랑 영역과 흰 테두리와 설명을 그린다.
    색상·회전·출력 영역을 눈으로 확인하기 위한 구성이다.
    """
    from PIL import Image, ImageDraw

    image = Image.new("RGB", (WIDTH, HEIGHT), "black")
    draw = ImageDraw.Draw(image)
    for i, color in enumerate(("red", "green", "blue")):
        draw.rectangle((i * 80, 0, i * 80 + 79, 179), fill=color)
    draw.rectangle((0, 0, WIDTH - 1, HEIGHT - 1), outline="white", width=2)
    draw.text((12, 192), "ST7789 240x240", fill="white")
    draw.text((12, 214), "TOP RGB / WHITE BORDER", fill="white")
    return image


def run(args):
    """
    이 함수는 장치와 프레임 루프를 담당하며, 선택한 모드를 실행할 때 사용된다.
    LOW 입력을 수집한 뒤 Game.update와 render를 호출하고 LCD 전송을 반복한다.
    입력·규칙·출력을 연결하고 ExitStack으로 정리하기 위한 구성이다.
    """
    if args.mode == "diagnose":
        diagnose()
        return
    LOG.info("Running %s; config=%s; difficulty times=%s",
             Path(__file__).resolve(), Path(config.__file__).resolve(), config.DIFFICULTIES)
    with ExitStack() as stack:
        lcd, gpio = open_hardware(stack, args)
        game = Game()
        held = frozenset()
        previous = monotonic()
        started = previous
        if lcd is not None:
            lcd.image(lcd_test_frame() if args.mode == "lcd-test" else render(game))
            gpio["backlight"].value = True
            LOG.info("First frame sent; D26 backlight enabled (verify on LCD)")
        while not args.seconds or monotonic() - started < args.seconds:
            now = monotonic()
            if args.mode != "lcd-test":
                current = frozenset(
                    button for button in (*BUTTONS, "c") if not gpio[button].value
                )
                if current != held:
                    LOG.info("Buttons held=%s", ",".join(sorted(current)) or "(none)")
                if args.mode == "game":
                    # 매 프레임 GPIO 입력과 직전 입력의 차이를 구해 새 누름만 이벤트로 전달한다.
                    pressed = tuple(button for button in BUTTONS if button in current - held)
                    # C는 검사 로그에만 사용하고, 실제 게임에는 방향과 A/B 입력만 전달한다.
                    previous_state = game.state
                    game.update(now - previous, InputState(current & frozenset(BUTTONS), pressed))
                    if game.state is State.INTRO and previous_state is not State.INTRO:
                        LOG.info("Run selected: scenario=%s difficulty=%s time_limit=%ss",
                                 game.scenario.label, game.difficulty, game.time_limit)
                    lcd.image(render(game))
                held = current
            previous = now
            # 이미 사용한 처리 시간을 제외한 만큼 쉬어 약 30FPS의 출력 주기를 목표로 한다.
            sleep(max(0, 1 / 30 - (monotonic() - now)))


def main():
    """
    이 함수는 옵션·로그·종료 신호를 담당하며, 프로그램 때작과 종료 때 사용된다.
    SIGTERM을 중단 예외로 전환하고 run을 실행한 후 원래 핸들러를 복원한다.
    Ctrl-C와 SIGTERM에서도 정리 경로를 실행하기 위한 구성이다.
    """
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    args = parse_args()
    # SIGTERM from a terminal/process manager unwinds ExitStack like Ctrl-C.
    def terminate(_signum, _frame):
        """
        이 함수는 실행 중인 루프를 담당하며, SIGTERM 수신 때 사용된다.
        KeyboardInterrupt를 발생시킵니다.
        ExitStack을 거쳐 정상적인 자원 해제를 유도하기 위한 구성이다.
        """
        raise KeyboardInterrupt
    previous_handler = signal.signal(signal.SIGTERM, terminate)
    try:
        run(args)
    except KeyboardInterrupt:
        LOG.info("Stopped; hardware resources released")
    except Exception:
        LOG.exception("Hardware run failed; acquired resources released")
        raise
    finally:
        signal.signal(signal.SIGTERM, previous_handler)


if __name__ == "__main__":
    main()
