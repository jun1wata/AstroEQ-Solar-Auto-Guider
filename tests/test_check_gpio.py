import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from check_gpio import check_gpio


class CheckGpioTests(unittest.TestCase):
    def check(self, chip, label, *, require_rp1=True, require_bcm2835=False):
        class Factory:
            def __init__(self):
                self.chip = chip
                self.close = Mock()

        device = SimpleNamespace(ensure_pin_factory=Mock(), pin_factory=Factory())
        lgpio = SimpleNamespace(
            gpiochip_open=Mock(return_value=123),
            gpio_get_chip_info=Mock(return_value=(0, 54, f"gpiochip{chip}", label)),
            gpiochip_close=Mock(),
        )
        with patch.dict(sys.modules, {
            "lgpio": lgpio,
            "gpiozero": SimpleNamespace(Device=device),
            "gpiozero.pins.lgpio": SimpleNamespace(LGPIOFactory=Factory),
        }), patch("check_gpio.version", return_value="2.0.1"):
            try:
                return check_gpio(
                    require_rp1=require_rp1,
                    require_bcm2835=require_bcm2835,
                )
            finally:
                lgpio.gpiochip_open.assert_called_once_with(chip)
                lgpio.gpiochip_close.assert_called_once_with(123)
                device.pin_factory.close.assert_called_once()

    def test_rp1_is_accepted_at_either_kernel_number(self):
        for chip in (0, 4):
            with self.subTest(chip=chip):
                self.assertIn(f"gpiochip{chip} (pinctrl-rp1", self.check(chip, "pinctrl-rp1"))

    def test_wrong_controller_is_rejected_even_if_open_succeeds(self):
        with self.assertRaisesRegex(RuntimeError, "expected pinctrl-rp1"):
            self.check(4, "gpio-brcmstb")

    def test_pi3_bcm2835_controller_is_accepted_on_gpiochip0(self):
        result = self.check(
            0,
            "pinctrl-bcm2835",
            require_rp1=False,
            require_bcm2835=True,
        )
        self.assertIn("gpiochip0 (pinctrl-bcm2835, 54 lines)", result)

    def test_pi3_rejects_an_unexpected_controller(self):
        with self.assertRaisesRegex(RuntimeError, "expected pinctrl-bcm2835"):
            self.check(
                1,
                "brcmvirt-gpio",
                require_rp1=False,
                require_bcm2835=True,
            )
