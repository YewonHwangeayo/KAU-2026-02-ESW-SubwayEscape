"""
이 파일은 하드웨어 어댑터를 담당하며, 테스트 검색 및 실행 때 사용된다.
모의 장치와 단언문으로 검증한다.
실기 검증과 별개로 코드 회귀를 탐지하기 위한 구성이다.
"""

from contextlib import ExitStack
import errno
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch
import sys

import pi_main


class PiHardwareTests(unittest.TestCase):
    """
    이 클래스는 하드웨어 어댑터를 담당하며, 테스트 모음 실행 때 사용된다.
    TestCase 메서드들을 독립적으로 실행한다.
    검증 실패 위치를 구분하기 위한 구성이다.
    """
    def args(self, *extra):
        """
        이 함수는 실습 LCD 설정과 추가 인자를 담당하며, 실행 옵션 준비 때 사용된다.
        실제 parse_args를 호출한다.
        실행 시와 같은 옵션 형식으로 검사하기 위한 구성이다.
        """
        return pi_main.parse_args(["--rotation", "180", "--baudrate", "24000000", *extra])

    def modules(self, fail_role=None, fail_lcd=False):
        """
        이 함수는 board·digitalio·spidev·LCD 대체 모듈을 담당하며, 장치 모의 환경 준비 때 사용된다.
        Mock으로 핀과 호출 기록을 만들고 선택한 오류를 주입한다.
        Pi 없이 자원 관리와 초기화 순서를 검증하기 위한 구성이다.
        """
        events = []
        ports = []
        def port(pin):
            """
            이 함수는 핀 요청·해제 기록을 담당하며, 테스트가 핀을 요청할 때 사용된다.
            선택한 핀에서는 EBUSY 오류를 발생시키고 나머지 핀에서는 Mock 객체를 반환한다.
            부분 초기화 실패 경로를 재현하기 위한 구성이다.
            """
            events.append(("request", pin))
            if pin == fail_role:
                raise OSError(errno.EBUSY, "busy")
            obj = Mock(value=True)
            obj.deinit.side_effect = lambda: events.append(("release", pin))
            ports.append(obj)
            return obj

        board = SimpleNamespace(**{name: name for name in pi_main.DEFAULT_PINS.values()})
        digitalio = SimpleNamespace(DigitalInOut=port, Pull=SimpleNamespace(UP="pullup"))
        raw = Mock()
        raw.close.side_effect = lambda: events.append(("spi-close",))
        constructor = Mock(side_effect=RuntimeError("LCD failed") if fail_lcd else None)
        modules = {
            "board": board, "digitalio": digitalio,
            "spidev": SimpleNamespace(SpiDev=lambda: raw),
            "adafruit_rgb_display": SimpleNamespace(
                st7789=SimpleNamespace(ST7789=constructor)
            ),
        }
        return modules, events, ports, raw, constructor

    def test_mapping_and_cs_kernel_ownership(self):
        """
        이 함수는 핀 매핑·LCD 설정·CE0 중복 요청 방지·정리 순서를 담당하며, 해당 회귀 테스트 실행 때 사용된다.
        모의 객체로 호출과 해제를 추적하여 검증한다.
        요구한 동작이 수정 후에도 유지되는지 확인하기 위한 구성이다.
        """
        modules, events, ports, raw, constructor = self.modules()
        with patch.dict(sys.modules, modules):
            with ExitStack() as stack:
                _, gpio = pi_main.open_hardware(stack, self.args())
                self.assertEqual(set(gpio), set(pi_main.DEFAULT_PINS) - {"cs"})
                self.assertNotIn(("request", "CE0"), events)
                raw.open.assert_called_once_with(0, 0)
                self.assertFalse(raw.no_cs)
                kwargs = constructor.call_args.kwargs
                self.assertIsNone(kwargs["cs"])
                self.assertEqual((kwargs["width"], kwargs["height"], kwargs["y_offset"]),
                                 (240, 240, 80))
                self.assertEqual((kwargs["rotation"], kwargs["baudrate"]), (180, 24000000))
                gpio["backlight"].switch_to_output.assert_called_once_with(value=False)
            self.assertEqual(events[-1], ("spi-close",))
            for port in ports:
                port.deinit.assert_called_once()

    def test_partial_initialization_and_lcd_failure_release_resources(self):
        """
        이 함수는 GPIO 및 LCD 초기화 실패 시 획득 리소스 해제를 담당하며, 해당 회귀 테스트 실행 때 사용된다.
        모의 객체로 호출과 해제를 추적하여 검증한다.
        요구한 동작이 수정 후에도 유지되는지 확인하기 위한 구성이다.
        """
        for options in ({"fail_role": "D24"}, {"fail_lcd": True}):
            modules, events, ports, raw, _ = self.modules(**options)
            with patch.dict(sys.modules, modules):
                with self.assertRaises((OSError, RuntimeError)):
                    with ExitStack() as stack:
                        pi_main.open_hardware(stack, self.args())
            raw.close.assert_called_once()
            for port in ports:
                port.deinit.assert_called_once()

    def test_button_test_never_opens_spi(self):
        """
        이 함수는 버튼 전용 검사에서 SPI와 LCD를 열지 않는지를 담당하며, 해당 회귀 테스트 실행 때 사용된다.
        모의 객체로 호출과 해제를 추적하여 검증한다.
        요구한 동작이 수정 후에도 유지되는지 확인하기 위한 구성이다.
        """
        modules, events, _, raw, constructor = self.modules()
        with patch.dict(sys.modules, modules):
            with ExitStack() as stack:
                lcd, gpio = pi_main.open_hardware(
                    stack, pi_main.parse_args(["--mode", "buttons-test"])
                )
                self.assertIsNone(lcd)
                self.assertEqual(set(gpio), set((*pi_main.BUTTONS, "c")))
        raw.open.assert_not_called()
        constructor.assert_not_called()

    def test_lcd_test_never_requests_buttons(self):
        """
        이 함수는 LCD 전용 검사에서 버튼 핀을 요청하지 않는지를 담당하며, 해당 회귀 테스트 실행 때 사용된다.
        모의 객체로 호출과 해제를 추적하여 검증한다.
        요구한 동작이 수정 후에도 유지되는지 확인하기 위한 구성이다.
        """
        modules, events, _, _, _ = self.modules()
        with patch.dict(sys.modules, modules):
            with ExitStack() as stack:
                _, gpio = pi_main.open_hardware(stack, self.args("--mode", "lcd-test"))
                self.assertEqual(set(gpio), {"dc", "reset", "backlight"})

    def test_spi_adapter_configure_write_and_release(self):
        """
        이 함수는 SPI 잠금·통신 형식·부분 버퍼 전송·닫기를 담당하며, 해당 회귀 테스트 실행 때 사용된다.
        모의 객체로 호출과 해제를 추적하여 검증한다.
        요구한 동작이 수정 후에도 유지되는지 확인하기 위한 구성이다.
        """
        modules, _, _, raw, _ = self.modules()
        with patch.dict(sys.modules, modules):
            with ExitStack() as stack:
                spi = pi_main.KernelSPI(stack)
                self.assertTrue(spi.try_lock())
                self.assertFalse(spi.try_lock())
                spi.configure(baudrate=24000000, polarity=1, phase=1)
                self.assertEqual(raw.mode, 3)
                spi.write(b"abcd", start=1, end=3)
                self.assertEqual(bytes(raw.writebytes2.call_args.args[0]), b"bc")
                spi.unlock()
                self.assertTrue(spi.try_lock())
                spi.unlock()
            raw.close.assert_called_once()

    def test_duplicate_alias_reserved_pin_and_classroom_defaults(self):
        """
        이 함수는 중복 별칭·예약 핀·잘못된 속도와 실습 기본값을 담당하며, 해당 회귀 테스트 실행 때 사용된다.
        모의 객체로 호출과 해제를 추적하여 검증한다.
        요구한 동작이 수정 후에도 유지되는지 확인하기 위한 구성이다.
        """
        for flags in (["--a", "D8"], ["--a", "D10"], ["--a", "bad"],
                      ["--cs", "D5"], ["--baudrate", "0"]):
            with self.subTest(flags=flags), patch("sys.stderr"):
                with self.assertRaises(SystemExit):
                    self.args(*flags)
        args = pi_main.parse_args([])
        self.assertEqual((args.rotation, args.baudrate, args.y_offset), (180, 24000000, 80))

    def test_lcd_first_frame_and_backlight_shutdown(self):
        """
        이 함수는 첫 LCD 프레임 크기와 종료 시 백라이트·SPI 정리를 담당하며, 해당 회귀 테스트 실행 때 사용된다.
        모의 객체로 호출과 해제를 추적하여 검증한다.
        요구한 동작이 수정 후에도 유지되는지 확인하기 위한 구성이다.
        """
        modules, events, ports, raw, constructor = self.modules()
        lcd = Mock()
        constructor.return_value = lcd
        with patch.dict(sys.modules, modules):
            pi_main.run(self.args("--mode", "lcd-test", "--seconds", "0.001"))
        self.assertEqual(lcd.image.call_args.args[0].size, (240, 240))
        self.assertFalse(ports[2].value)
        raw.close.assert_called_once()


if __name__ == "__main__":
    unittest.main()
