"""Read only the rotary push-switch used to acknowledge startup GPS data."""
import time


def wait_for_press_release(button):
    while button.is_pressed:
        time.sleep(0.05)
    while not button.is_pressed:
        time.sleep(0.05)
    while button.is_pressed:
        time.sleep(0.05)


def main(wait=wait_for_press_release):
    from gpiozero import Button
    from gpiozero.pins.lgpio import LGPIOFactory
    with LGPIOFactory() as factory:
        with Button(13, pull_up=True, bounce_time=0.035, pin_factory=factory) as button:
            print('ROTARY_READY', flush=True)
            wait(button)
    print('ROTARY_CONFIRMED', flush=True)


if __name__ == '__main__':
    main()
