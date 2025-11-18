# mock_gpio.py
def setmode(mode):
    print(f"Mock setmode({mode})")

def setup(pin, mode, pull_up_down=None):
    print(f"Mock setup(pin={pin}, mode={mode}, pull_up_down={pull_up_down})")

def input(pin):
    print(f"Mock input(pin={pin})")
    return 0  # or 1, depending on test

def cleanup():
    print("Mock cleanup")

# Constants to mock the real RPi.GPIO ones
BCM = 'BCM'
IN = 'IN'
PUD_UP = 'PUD_UP'
LOW = 0
HIGH = 1
