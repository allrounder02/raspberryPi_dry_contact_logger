import pandas as pd
from unittest.mock import MagicMock, patch
from main import send_to_odmf

def test_send_to_odmf():
    df = pd.DataFrame([{
        "id": 0, "dataset": 123, "time": pd.Timestamp.now(),
        "value": 1, "is_error": False
    }])

    creds = {"basic_user": "u", "basic_password": "p", "user": "x", "password": "y"}

    fake_api = MagicMock()
    fake_context = MagicMock()
    fake_context.__enter__.return_value = fake_api

    with patch("main.odmfclient.login", return_value=fake_context):
        send_to_odmf(df, "http://test", creds)

    fake_api.dataset.addrecords_parquet.assert_called_once()
