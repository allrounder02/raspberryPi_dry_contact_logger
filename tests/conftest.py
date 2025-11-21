import sys
import os
import pytest

# ensure main.py can be imported
sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

# automatically use mock_gpio instead of real RPi.GPIO
@pytest.fixture(autouse=True)
def mock_gpio(monkeypatch):
    import mock_gpio
    monkeypatch.setattr("main.GPIO", mock_gpio)
