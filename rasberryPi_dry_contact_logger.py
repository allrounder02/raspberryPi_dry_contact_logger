"""This code aims to establish a connection between the dry contact wires for appliances 
   and the GPIO Pins of the rasberryPi
   
The code creates a dataframe of this structure and sents it to ODMF

id | dataset | time         | value | is_error
----------------------------------------------
 0 |   1234  | 2025-04-02   |    0  | False
 0 |   1235  | 2025-04-02   |    0  | False



Write requirements.txt:

pandas >= 2.0.0
odmfclient
RPi

"""
try:
    import RPi.GPIO as GPIO
except ImportError:
    import mock_gpio as GPIO

# import RPi.GPIO as GPIO
import pandas as pd
import time
from datetime import datetime
import odmfclient
from odmfclient.apiclient import AuthorizationError, APIError # umständlich weil nicht in odmfclient init datei
import requests
# importing pythons own logger library
import logging

from requests.auth import HTTPBasicAuth # only for testing outside ODMF-Network
from dotenv import load_dotenv
import os
# alles entweder in name=main oder in YAML bibliothek
load_dotenv(dotenv_path=".env")

basic_user = os.getenv("BASIC_USER")
basic_password = os.getenv("BASIC_PASSWORD")

user = os.getenv("ODMF_USER")
password = os.getenv("ODMF_PASSWORD")



# Configure logging
log_file = 'fridge_logger.log'
logging.basicConfig(
    filename=log_file,
    level=logging.INFO,
    format='%(asctime)s %(levelname)s:%(message)s',
    datefmt='%Y-%m-%d %H:%M:%S'
)
logger = logging.getLogger(__name__)

import yaml

with open("config.yaml", "r") as f:
    config = yaml.safe_load(f)

fridge_pins = config["gpio"]
odmf_ds = config["datasets"]
upload_interval = config["upload"]["interval"]


url = 'https://data.fb09.uni-giessen.de/ifz'  # official URL
# url = 'http://localhost:8080/' # Training URL for own Server
def init_gpio(fridge_pins: dict):
    """
    Initializes the pins for the dry contacts of the fridge alarms
    """
    GPIO.setmode(GPIO.BCM)
    for pin in fridge_pins.values():
        GPIO.setup(pin, GPIO.IN, pull_up_down=GPIO.PUD_UP)  # Using internal pull-up resistor


def read_fridge_states(fridge_pins: dict) -> dict:
    """Read the current state of each fridge. Returns dict of states for each fridge"""
    states = {}
    for fridge, pin in fridge_pins.items():
        state = GPIO.input(pin)
        # In NO configuration, GPIO.LOW (0) means door is closed, GPIO.HIGH (1) means door is open
        states[fridge] = 0 if state == GPIO.HIGH else 1
    return states


def create_dataframe(odmf_ds: dict, fridge_state: dict) -> pd.DataFrame:
    """
    Build one row *per fridge*, as required by ODMF. new code
    """

    rows = []
    now = pd.to_datetime('now')

    for fridge_name, value in fridge_state.items():
        if fridge_name not in odmf_ds:
            # Skip fridges that have no dataset assigned
            continue

        rows.append({
            "id": 0,
            "dataset": odmf_ds[fridge_name],
            "time": now,
            "value": value,
            "is_error": False
        })

    return pd.DataFrame(rows)


def log_data() -> pd.DataFrame:
    """Log the current states with a timestamp."""

    # Generate a timestamp variable using datetime
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    # pass 'fridge_pins' to 'read_fridge_states'
    states = read_fridge_states(fridge_pins)
    df = create_dataframe(odmf_ds, states)
    print(f"Logged data at {timestamp}")
    return df


def send_to_odmf(data_log: pd.DataFrame):
    """Upload DataFrame to ODMF with detailed error diagnostics."""

    # BasicAuth für externe Zugriffe
    basic_auth = HTTPBasicAuth(basic_user, basic_password)

    try:
        with odmfclient.login(url, user, password, session_auth=basic_auth) as api:
            try:
                result = api.dataset.addrecords_parquet(data_log)
                logger.info(f"Upload OK → {len(data_log)} records sent.")
                logger.debug(f"Server response: {result}")

            except AuthorizationError:
                logger.error("Upload failed → authorization error during upload.")
                raise

            except APIError as api_err:
                logger.error("ODMF API rejected the upload.")
                logger.error(f"Reason: {str(api_err)}")
                raise

            except Exception as other_err:
                logger.error("Unexpected error while sending data:")
                logger.error(str(other_err))
                raise

    except AuthorizationError:
        logger.error("Login failed → wrong username or password.")
        raise

    except requests.ConnectionError:
        logger.error("Connection to ODMF server failed → network issue.")
        raise

    except requests.Timeout:
        logger.error("Timeout → ODMF server unreachable.")
        raise



if __name__ == '__main__':
    try:
        init_gpio(fridge_pins)
        os.makedirs("log_data", exist_ok=True)

        while True:
            data_log = log_data()  # Log data and store it as dataframe
            now = datetime.now().strftime("%Y%m%d_%H%M%S")  # Cleaner filename
            data_log.to_csv(f'log_data/data_log_{now}.csv', index=False)

            send_to_odmf(data_log)  # Uncomment for live uploads
            time.sleep(upload_interval)  # Wait 30 seconds (or 3600 for one hour)
    except KeyboardInterrupt:
        print("Exiting...")
        GPIO.cleanup()

