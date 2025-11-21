import os
import time
import logging
from datetime import datetime, timedelta
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pandas as pd
import yaml

try:
    import RPi.GPIO as GPIO
except ImportError:
    import mock_gpio as GPIO

from requests.auth import HTTPBasicAuth
from dotenv import load_dotenv

import odmfclient
from odmfclient.apiclient import AuthorizationError, APIError


# -------------------------------------------------------
# GLOBAL SHARED STATE (minimal!)
# -------------------------------------------------------
CURRENT_STATE = {}   # contains latest fridge pin states for web dashboard


# -------------------------------------------------------
# LOGGER SETUP
# -------------------------------------------------------
def init_logger():
    logging.basicConfig(
        filename='fridge_logger.log',
        level=logging.INFO,
        format='%(asctime)s %(levelname)s:%(message)s',
        datefmt='%Y-%m-%d %H:%M:%S'
    )
    return logging.getLogger(__name__)

logger = init_logger()


# -------------------------------------------------------
# CONFIG + ENVIRONMENT
# -------------------------------------------------------
def load_config():
    with open("config.yaml", "r") as f:
        return yaml.safe_load(f)

def load_env():
    load_dotenv(dotenv_path=".env")
    return {
        "basic_user": os.getenv("BASIC_USER"),
        "basic_password": os.getenv("BASIC_PASSWORD"),
        "user": os.getenv("ODMF_USER"),
        "password": os.getenv("ODMF_PASSWORD"),
    }


# -------------------------------------------------------
# GPIO HANDLING
# -------------------------------------------------------
def init_gpio(fridge_pins: dict):
    GPIO.setmode(GPIO.BCM)
    for pin in fridge_pins.values():
        GPIO.setup(pin, GPIO.IN, pull_up_down=GPIO.PUD_UP)


def read_fridge_states(fridge_pins: dict) -> dict:
    states = {}
    for fridge, pin in fridge_pins.items():
        raw = GPIO.input(pin)
        states[fridge] = 0 if raw == GPIO.HIGH else 1
    return states


# -------------------------------------------------------
# DATAFRAME CREATION
# -------------------------------------------------------
import random

def create_dataframe(odmf_ds: dict, fridge_state: dict) -> pd.DataFrame:
    rows = []
    now = datetime.now().isoformat()

    for fridge, value in fridge_state.items():
        if fridge not in odmf_ds:
            continue

        rows.append({
            "id": random.getrandbits(63),    # SAFE SIGNED INT64
            "dataset": int(odmf_ds[fridge]),
            "time": now,
            "value": int(value),
            "is_error": False
        })

    return pd.DataFrame(rows)




def save_local(df: pd.DataFrame):
    os.makedirs("log_data", exist_ok=True)
    now = datetime.now().strftime("%Y%m%d_%H%M%S")
    df.to_csv(f"log_data/data_log_{now}.csv", index=False)


# -------------------------------------------------------
# ODMF UPLOAD
# -------------------------------------------------------

def debug_df(df):
    print("\n====== DEBUG DATAFRAME ======\n")
    print(df)
    print("\n---- dtypes ----\n")
    print(df.dtypes)
    print("\nRows:", len(df))

    print("\n---- Unique Datasets ----")
    print(df["dataset"].unique())

    print("\n---- Sample row ----")
    if len(df) > 0:
        print(df.iloc[0])

    print("\n=============================\n")

def check_dataset_existence(url, creds, ds):
    try:
        with odmfclient.login(url, creds["user"], creds["password"]) as api:
            api.dataset.metadata(ds)
            print(f"✅ Dataset {ds} exists and is accessible.")
            return True
    except Exception as e:
        print(f"❌ Dataset {ds} does NOT exist or is not writable:", e)
        return False



def send_to_odmf(df: pd.DataFrame, url: str, creds: dict):
    debug_df(df)

    print("\n### TESTING DATASETS FOR EXISTENCE ###")
    for ds in df["dataset"].unique():
        check_dataset_existence(url, creds, int(ds))
    print("######################################\n")

    # ODMF wants session_auth as a tuple, not a HTTPBasicAuth object.
    basic_auth = (creds["basic_user"], creds["basic_password"])

    try:
        with odmfclient.login(url, creds["user"], creds["password"], session_auth=basic_auth) as api:
            result = api.dataset.addrecords_parquet(df)
            logger.info(f"Upload OK – {len(df)} records")
            logger.debug(f"Server response: {result}")

    except AuthorizationError:
        logger.error("Authorization error during upload")
        raise
    except APIError as e:
        logger.error(f"ODMF API error: {e}")
        raise
    except Exception as e:
        logger.error(f"Unexpected upload error: {e}")
        raise


# -------------------------------------------------------
# HTML DASHBOARD - gets imported
# -------------------------------------------------------
TEMPLATE_PATH = "templates/status.html"

def load_html_template():
    with open(TEMPLATE_PATH, "r", encoding="utf-8") as f:
        return f.read()



def build_html_status_page(state_dict: dict) -> str:
    template = load_html_template()
    rows = ""
    for fridge, value in state_dict.items():
        color_class = "green" if value == 1 else "red"
        label = "OPEN" if value == 1 else "CLOSED"
        rows += f"<tr><td>{fridge}</td><td class='{color_class}'>{label}</td></tr>"

    # simple and safe: replace only the placeholder
    return template.replace("{rows}", rows)




# -------------------------------------------------------
# HTTP SERVER HANDLER
# -------------------------------------------------------
class StatusHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        html = build_html_status_page(CURRENT_STATE)
        self.send_response(200)
        self.send_header("Content-type", "text/html")
        self.end_headers()
        self.wfile.write(html.encode("utf-8"))

    def log_message(self, *args, **kwargs):
        return  # silence HTTP logs


def start_webserver():
    server = HTTPServer(("0.0.0.0", 8080), StatusHandler)
    print("Web dashboard running on http://localhost:8080/")
    server.serve_forever()


# -------------------------------------------------------
# MAIN LOGGER LOOP
# -------------------------------------------------------
def run():
    config = load_config()
    creds = load_env()

    fridge_pins = config["gpio"]
    odmf_ds = config["datasets"]
    upload_interval = config["upload"]["interval"]
    url = "https://data.fb09.uni-giessen.de/ifz"

    init_gpio(fridge_pins)

    last_state = None
    last_upload = datetime.min
    THREE_HOURS = timedelta(hours=3)

    while True:
        now = datetime.now()
        current_state = read_fridge_states(fridge_pins)

        # update shared web state
        global CURRENT_STATE
        CURRENT_STATE = current_state.copy()

        state_changed = (current_state != last_state)
        time_expired = (now - last_upload >= THREE_HOURS)

        if state_changed or time_expired:
            df = create_dataframe(odmf_ds, current_state)
            save_local(df)
            send_to_odmf(df, url, creds)

            last_state = current_state
            last_upload = now

        time.sleep(upload_interval)


# -------------------------------------------------------
# ENTRY POINT
# -------------------------------------------------------
if __name__ == "__main__":
    try:
        threading.Thread(target=start_webserver, daemon=True).start()
        run()
    except KeyboardInterrupt:
        GPIO.cleanup()
        print("Exiting...")
