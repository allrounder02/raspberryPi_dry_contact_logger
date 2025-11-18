# Raspberry Pi Dry Contact Logger

A lightweight monitoring and logging system for Raspberry Pi that reads **dry contact signals** (e.g., fridge doors, alarms, switches) 
through GPIO pins and uploads them to the [ODMF Framework](https://github.com/jlu-ilr-hydro/odmfclient) for structured environmental data management.


The system supports:
- Multiple fridge/sensor inputs  
- External configuration through `config.yaml`  
- ODMF authentication + optional BasicAuth (for external networks)  
- Robust logging with error diagnostics  
- CSV archiving  

Example structure of the recorded data:
```
id | dataset | time                | value | is_error
------------------------------------------------------
0  |  1234   | 2025-04-02 12:34:56 |   0   | False
```


---

## 📦 Features

- Reads dry-contact states via Raspberry Pi GPIO (BCM numbering)
- Automatically builds ODMF-compliant data records
- Uploads data as Parquet using `odmfclient`
- Configurable pin mapping and dataset IDs via YAML
- Stores local CSV logs for redundancy
- Detailed error logging and diagnostics
- Environment variable–based authentication

---

## 🧱 Project Structure

```
project/
│── main.py
│── config.yaml
│── .env
│── requirements.txt
│── fridge_logger.log
│── log_data/
│     └── data_log_YYYYMMDD_HHMMSS.csv
```

---

## 🔧 Installation

### Requirements

- Raspberry Pi (3, 4, Zero2, 5) with GPIO access  
- Python ≥ 3.7  
- ODMF account & dataset IDs  
- Network access to the ODMF server  
- For reverse proxy authentification: external BasicAuth credentials  

### Install Dependencies

```bash
pip install -r requirements.txt
```

`requirements.txt`:
```
pandas>=2.0.0
odmfclient
python-dotenv
RPi.GPIO
PyYAML
requests
```

---

## 🔐 Environment Variables (`.env`)

Create a `.env` file:

```
ODMF_USER=your_odmf_username
ODMF_PASSWORD=your_odmf_password

# Only required when accessing ODMF externally
BASIC_USER=external_basic_auth_user
BASIC_PASSWORD=external_basic_auth_password
```

---

## ⚙️ Configuration (`config.yaml`)

Define GPIO-to-sensor mappings and dataset IDs:

```yaml
gpio:
  Fridge_01: 2
  Fridge_02: 3
  Fridge_03: 4
  ...

datasets:
  Fridge_01: 1001
  Fridge_02: 1002
  Fridge_03: 1003
  ...

upload:
  interval: 30   # seconds
```

---

## 🚀 Running the Logger

```bash
python3 main.py
```

The logger will:

1. Read the GPIO states of all fridges  
2. Build an ODMF-ready DataFrame  
3. Save the data locally as CSV  
4. Send the data to ODMF  
5. Repeat based on `upload.interval` from the YAML  

---

## 🛰 ODMF Integration

The logger uploads data using the ODMF client:

- Data is transmitted in **Parquet format**
- `odmfclient.login()` handles authentication
- Optional BasicAuth is used for external access (e.g., outside the University network)
- Uses ODMF endpoint:

```python
url = "https://data.fb09.uni-giessen.de/ifz"
```

Error handling includes:
- Connection errors  
- Timeouts  
- ODMF validation errors  
- Authentication failures  

Each upload attempt is logged in `fridge_logger.log`.

---

## 🔁 Deployment (recommended approach)

### 1) Systemd service (recommended)

Create:

```
/etc/systemd/system/fridge-logger.service
```

```ini
[Unit]
Description=Raspberry Pi Dry Contact Logger
After=network.target

[Service]
User=pi
WorkingDirectory=/home/pi/dry_logger
ExecStart=/usr/bin/python3 main.py
EnvironmentFile=/home/pi/dry_logger/.env
Restart=always

[Install]
WantedBy=multi-user.target
```

Enable:

```bash
sudo systemctl daemon-reload
sudo systemctl enable fridge-logger
sudo systemctl start fridge-logger
```

### 2) Cronjob (fallback)

```bash
@reboot python3 /home/pi/dry_logger/main.py &
```

---
## 👤 Authors

- Developed by **allrounder02**
- ODMF Framework by P.Kraft @JLU Giessen

---

## 📜 License

MIT License

---

## 🚦 Project Status

Actively maintained and ready for Raspberry Pi deployment.
