#!/usr/bin/env python3
"""Check the service's GPIO backend without requesting any GPIO lines."""

import argparse
from importlib.metadata import version
from pathlib import Path


def check_gpio(require_rp1: bool, require_bcm2835: bool = False) -> str:
    import lgpio
    from gpiozero import Device
    from gpiozero.pins.lgpio import LGPIOFactory

    # The tracking process uses GPIO Zero's default factory. The UI encoder
    # constructs LGPIOFactory() directly. Check both entry points.
    Device.ensure_pin_factory()
    default = Device.pin_factory
    try:
        if not isinstance(default, LGPIOFactory):
            raise RuntimeError(f"GPIO Zero selected {type(default).__name__} instead of lgpio")
        encoder = LGPIOFactory()
        try:
            if default.chip != encoder.chip:
                raise RuntimeError("GPIO Zero and the encoder selected different GPIO chips")
        finally:
            encoder.close()

        handle = lgpio.gpiochip_open(default.chip)
        try:
            status, lines, name, label = lgpio.gpio_get_chip_info(handle)
            if status != 0:
                raise RuntimeError(f"gpio_get_chip_info returned {status}")
        finally:
            lgpio.gpiochip_close(handle)
        expected_label = (
            "pinctrl-rp1" if require_rp1
            else "pinctrl-bcm2835" if require_bcm2835
            else None
        )
        if expected_label is not None and label != expected_label:
            raise RuntimeError(f"{name} is labelled {label!r}; expected {expected_label}")
        return f"GPIO Zero {version('gpiozero')} via lgpio: {name} ({label}, {lines} lines)"
    finally:
        if default is not None:
            default.close()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    controller = parser.add_mutually_exclusive_group()
    controller.add_argument("--require-rp1", action="store_true")
    controller.add_argument("--require-bcm2835", action="store_true")
    args = parser.parse_args()
    try:
        print(check_gpio(args.require_rp1, args.require_bcm2835))
    except Exception as exc:
        nodes = ", ".join(path.name for path in sorted(Path("/dev").glob("gpiochip*")))
        parser.exit(1, f"GPIO backend failed: {exc}. Detected nodes: {nodes or 'none'}.\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
