"""
GPIO Diagnostic Tool for Raspberry Pi
-------------------------------------

This script tests and monitors all GPIO pins defined in the config.yaml file.
It checks whether:
- The GPIO pins can be initialized correctly
- Their current input state is readable
- They behave according to expected dry-contact logic (PUD_UP = HIGH by default)
- All fridge mappings are valid

Usage:
    python3 gpio_test.py
"""

import RPi.GPIO as GPIO # for use in rasberryPi
import time
import yaml
import sys
from datetime import datetime

CONFIG_PATH = "config.yaml"


def load_config(path: str):
    """Load YAML configuration file."""
    try:
        with open(path, "r") as f:
            return yaml.safe_load(f)
    except Exception as e:
        print(f"[ERROR] Failed to load {path}: {e}")
        sys.exit(1)


def init_gpio(pin_map: dict):
    """Safely initialize BCM pins as inputs with pull-up resistors."""
    GPIO.setmode(GPIO.BCM)

    for fridge, pin in pin_map.items():
        try:
            GPIO.setup(pin, GPIO.IN, pull_up_down=GPIO.PUD_UP)
        except Exception as e:
            print(f"[ERROR] Failed to setup GPIO {pin} for {fridge}: {e}")
            continue


def read_states(pin_map: dict) -> dict:
    """Return dict of fridge states (OPEN/CLOSED) based on GPIO input."""
    result = {}

    for fridge, pin in pin_map.items():
        try:
            raw = GPIO.input(pin)
            translated = "OPEN" if raw == GPIO.HIGH else "CLOSED"
            result[fridge] = (raw, translated)
        except Exception as e:
            result[fridge] = ("ERR", f"ERROR reading pin {pin}: {e}")

    return result


def print_states(states: dict):
    """Pretty-print states with timestamp."""

    ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    print(f"\n[{ts}] GPIO State Summary\n" + ("-" * 40))

    for fridge, (raw, translated) in states.items():
        print(f"{fridge:<15} Pinstate={raw:<3}  Status={translated}")

    print("-" * 40)


def run_monitor(pin_map: dict, delay: float = 1.0):
    """Live monitor loop."""
    try:
        while True:
            states = read_states(pin_map)
            print_states(states)
            time.sleep(delay)
    except KeyboardInterrupt:
        print("\nExiting GPIO monitor...")
        GPIO.cleanup()


if __name__ == "__main__":
    print("Loading GPIO test configuration...")

    config = load_config(CONFIG_PATH)
    fridge_pins = config.get("gpio", {})

    if not fridge_pins:
        print("[ERROR] No 'gpio' section found in config.yaml.")
        sys.exit(1)

    print(f"Detected {len(fridge_pins)} configured GPIO inputs.")

    print("Initializing GPIO pins...")
    init_gpio(fridge_pins)

    print("Starting live monitor (Ctrl+C to exit)...")
    run_monitor(fridge_pins)
