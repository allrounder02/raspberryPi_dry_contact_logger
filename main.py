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

# def create_dataframe(odmf_ds: dict, fridge_state: dict) -> pd.DataFrame:
#     rows = []
#     now = datetime.now().isoformat()
#
#     for fridge, value in fridge_state.items():
#         if fridge not in odmf_ds:
#             continue
#
#         rows.append({
#             "id": None,                                  # random.getrandbits(63),    # SAFE SIGNED INT64
#             "dataset": int(odmf_ds[fridge]),
#             "time": now,
#             "value": int(value),
#             "is_error": False
#         })
#
#     return pd.DataFrame(rows)

def create_dataframe(odmf_ds: dict, fridge_state: dict) -> pd.DataFrame:
    rows = []
    now = pd.Timestamp.utcnow()  # ODMF likes real datetime64 in UTC

    for fridge, value in fridge_state.items():
        if fridge not in odmf_ds:
            continue

        rows.append({
            "id": None,                                  # Let ODMF generate the ID
            "dataset": int(odmf_ds[fridge]),             # dataset ID (real number from ODMF)
            "time": now,                                 # proper datetime object
            "value": float(value),                       # float is safest for timeseries
            "is_error": bool(False)                      # explicitly cast for parquet
        })

    df = pd.DataFrame(rows)

    # enforce ODMF-compatible dtypes
    if not df.empty:
        df["time"] = pd.to_datetime(df["time"], utc=True)
        df["dataset"] = df["dataset"].astype("int64")
        df["value"] = df["value"].astype("float64")
        df["is_error"] = df["is_error"].astype("bool")

    return df





def save_local(df: pd.DataFrame):
    os.makedirs("log_data", exist_ok=True)
    now = datetime.now().strftime("%Y%m%d_%H%M%S")
    df.to_csv(f"log_data/data_log_{now}.csv", index=False)


# -------------------------------------------------------
# ODMF UPLOAD
# -------------------------------------------------------

def debug_df(df: pd.DataFrame):
    print("\n====== DEBUG DATAFRAME ======\n")

    # 1) Leerer Frame
    if df.empty:
        print("⚠ DataFrame is EMPTY")
        print("=============================\n")
        return

    # 2) Übersicht
    print(df)
    print("\n---- dtypes ----\n")
    print(df.dtypes)

    print(f"\nRows: {len(df)}\n")

    # 3) Unique datasets
    if "dataset" in df.columns:
        print("---- Unique Datasets ----")
        print(df["dataset"].unique())
        print()
    else:
        print("❌ Column 'dataset' missing!\n")

    # 4) Show sample row
    print("---- Sample row ----")
    try:
        print(df.iloc[0])
    except Exception:
        print("⚠ Could not display first row.")
    print("\n=============================\n")

    # ------------------------------
    # 5) Schema Validation for ODMF
    # ------------------------------

    required_cols = ["id", "dataset", "time", "value", "is_error"]

    print("### VALIDATING SCHEMA ###")

    # Check missing columns
    for col in required_cols:
        if col not in df.columns:
            print(f"❌ Missing column: {col}")

    # Check time type
    if not pd.api.types.is_datetime64_any_dtype(df["time"]):
        print("❌ Column 'time' is NOT datetime64 – FIX REQUIRED")

    # Check dataset type
    if not pd.api.types.is_integer_dtype(df["dataset"]):
        print("❌ Column 'dataset' must be int64")

    # Check value type
    if not (
        pd.api.types.is_float_dtype(df["value"])
        or pd.api.types.is_integer_dtype(df["value"])
    ):
        print("❌ Column 'value' must be float or int – NOT string/object")

    # Check is_error
    if not pd.api.types.is_bool_dtype(df["is_error"]):
        print("❌ Column 'is_error' must be boolean")

    # Check for objects → forbidden in Parquet!
    object_cols = [c for c in df.columns if df[c].dtype == "object" and c != "id"]
    if object_cols:
        print(f"❌ These columns have dtype=object and will break Parquet: {object_cols}")

    # Check time timezone
    if pd.api.types.is_datetime64_any_dtype(df["time"]):
        if df["time"].dt.tz is None:
            print("❌ 'time' column has NO timezone (tz-naive). ODMF expects UTC.")
        else:
            print(f"✓ time timezone: {df['time'].dt.tz}")

    print("### SCHEMA VALIDATION DONE ###\n")


def check_dataset_existence(url: str, creds: dict, ds_id: int):
    """
    Universal, safe check for dataset existence.
    Works even if dataset.get is NOT available on the server.
    Uses the direct url for the get method
    """

    basic_auth = (creds["basic_user"], creds["basic_password"])

    try:
        with odmfclient.login(
            url,
            creds["user"],
            creds["password"],
            session_auth=basic_auth
        ) as api:

            # Universal dataset existence check using raw GET:
            r = api.client.get(f"/api/dataset/{ds_id}")

            if 200 <= r.status_code < 300:
                print(f"✔ Dataset {ds_id} exists and is accessible.")
                return True

            if r.status_code == 403:
                print(f"❌ Dataset {ds_id} exists but is forbidden (403).")
                return False

            if r.status_code == 404:
                print(f"❌ Dataset {ds_id} does NOT exist (404).")
                return False

            print(f"⚠ Unexpected response for dataset {ds_id}: {r.status_code}")
            return False

    except AuthorizationError:
        print(f"❌ Login failed – cannot test dataset {ds_id}.")
        return False

    except Exception as e:
        print(f"⚠ Unexpected error while checking dataset {ds_id}: {e}")
        return False



# def send_to_odmf(df: pd.DataFrame, url: str, creds: dict): # auskommentiert
#     debug_df(df)
#
#     print("\n### TESTING DATASETS FOR EXISTENCE ###")
#     for ds in df["dataset"].unique():
#         check_dataset_existence(url, creds, int(ds))
#     print("######################################\n")
#
#     # ODMF wants session_auth as a tuple, not a HTTPBasicAuth object.
#     basic_auth = (creds["basic_user"], creds["basic_password"])
#
#     try:
#         with odmfclient.login(url, creds["user"], creds["password"], session_auth=basic_auth) as api:
#             result = api.dataset.addrecords_parquet(df)
#             logger.info(f"Upload OK – {len(df)} records")
#             logger.debug(f"Server response: {result}")
#
#     except AuthorizationError:
#         logger.error("Authorization error during upload")
#         raise
#     except APIError as e:
#         logger.error(f"ODMF API error: {e}")
#         raise
#     except Exception as e:
#         logger.error(f"Unexpected upload error: {e}")
#         raise
def send_to_odmf(df: pd.DataFrame, url: str, creds: dict):
    debug_df(df)

    # ----------------------------------------------------------------------
    # 1) Empty DataFrame? Dann laden wir NICHT hoch (ODMF crasht sonst)
    # ----------------------------------------------------------------------
    if df.empty:
        logger.warning("DataFrame is empty – skipping ODMF upload.")
        return

    # ----------------------------------------------------------------------
    # 2) Dataset existence check, aber korrekt!
    #    (dein alter check hat jeden Fehler als 'Dataset existiert nicht'
    #     fehlinterpretiert – jetzt passiert das nicht mehr)
    # ----------------------------------------------------------------------
    print("\n### TESTING DATASETS ###")
    for ds in df["dataset"].unique():
        try:
            check_dataset_existence(url, creds, int(ds))
        except Exception as e:
            logger.warning(f"Dataset {ds}: existence check failed – {e}")
    print("########################\n")

    # ----------------------------------------------------------------------
    # 3) Auth vorbereiten
    # ----------------------------------------------------------------------
    basic_auth = (creds["basic_user"], creds["basic_password"])

    # ----------------------------------------------------------------------
    # 4) Upload mit starker Fehlerbehandlung
    # ----------------------------------------------------------------------
    try:
        with odmfclient.login(
            url,
            creds["user"],
            creds["password"],
            session_auth=basic_auth
        ) as api:

            logger.info("Uploading records to ODMF...")
            result = api.dataset.addrecords_parquet(df)

            logger.info(f"Upload successful – {len(df)} rows written.")
            logger.debug(f"Server response: {result}")

    # ----------------------------------------------------------------------
    # 5) EXPLIZITE ODMF-Fehler behandeln
    # ----------------------------------------------------------------------
    except AuthorizationError:
        logger.error("ODMF AuthorizationError – check username/password or dataset permissions.")
        return

    except APIError as e:
        print("\n======= ODMF FULL ERROR =======")
        print(str(e))
        print("================================\n")

        if hasattr(e, "response") and e.response is not None:
            print("------ RAW SERVER RESPONSE ------")
            print(e.response.text)
            print("---------------------------------")

        return


    # ----------------------------------------------------------------------
    # 6) Catch-all für jeden anderen Mist
    # ----------------------------------------------------------------------
    except Exception as e:
        logger.error("Unexpected error during ODMF upload.")
        logger.error(str(e))
        return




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
