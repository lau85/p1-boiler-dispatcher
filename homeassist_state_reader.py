import datetime
import requests
import requests.certs
import ssl
import threading
import time
import state
import config
from change_logger import ChangeLogger
from requests.adapters import HTTPAdapter

# Home Assistant configuration
ENTITY_IDS = {
    "max_export_to_grid_power_boiler": "input_number.max_export_to_grid_power_boiler",
    "max_export_to_grid_power_boiler_buffer": "input_number.max_export_to_grid_power_boiler_buffer",
    "min_boiler_temperature": "input_number.min_boiler_temperature",
    "boiler_mode": "input_select.boiler_mode"

}

ERROR_PAUSE_SECONDS = 5
# The limits line is printed when it changes, and repeated if unchanged for this many seconds.
STATUS_LOG_REPEAT_INTERVAL = 30

class PreloadedCAAdapter(HTTPAdapter):
    # Loading the CA bundle costs ~2.5s CPU on a Raspberry Pi. requests 2.28 does it for every new
    # connection, and the server closes idle connections after 5s (shorter than our polling interval).
    # Load the bundle once into a shared SSL context and stop requests from reloading it.
    def __init__(self, *args, **kwargs):
        self._ssl_context = ssl.create_default_context(cafile=requests.certs.where())
        super().__init__(*args, **kwargs)

    def init_poolmanager(self, *args, **kwargs):
        kwargs["ssl_context"] = self._ssl_context
        super().init_poolmanager(*args, **kwargs)

    def cert_verify(self, conn, url, verify, cert):
        super().cert_verify(conn, url, verify, cert)
        conn.ca_certs = None
        conn.ca_cert_dir = None

def create_session():
    session = requests.Session()
    session.mount("https://", PreloadedCAAdapter())
    session.headers.update({
        "Authorization": f"Bearer {config.ACCESS_TOKEN}",
        "Content-Type": "application/json"
    })
    return session

def get_state(session, entity_id):
    url = f"{config.HOME_ASSISTANT_URL}/api/states/{entity_id}"
    response = session.get(url, timeout=5)
    if response.status_code == 200:
        return response.json().get("state")
    else:
        raise RuntimeError(
            f"Error fetching state for {entity_id}: {response.status_code} {response.text}"
        )

class HomeassistStateReader(threading.Thread):
    def __init__(self, state):
        super().__init__()
        self.state = state

    def run(self):
        print("Starting homeassistant state reader...")
        session = create_session()
        limits_logger = ChangeLogger(STATUS_LOG_REPEAT_INTERVAL)
        while True:
            try:
                max_export_power = int(float(get_state(session, ENTITY_IDS["max_export_to_grid_power_boiler"])))
                max_export_power_buffer = int(float(get_state(session, ENTITY_IDS["max_export_to_grid_power_boiler_buffer"])))
                min_boiler_temperature = int(float(get_state(session, ENTITY_IDS["min_boiler_temperature"])))
                boiler_mode = get_state(session, ENTITY_IDS["boiler_mode"])
                with self.state.homeassist_state_lock:
                    self.state.homeassist_max_export_power = max_export_power
                    self.state.homeassist_max_export_power_buffer = max_export_power_buffer
                    self.state.homeassist_min_boiler_temperature = min_boiler_temperature
                    self.state.homeassist_boiler_mode = boiler_mode
                limits_logger.log(f"max_export_to_grid_power_boiler: {max_export_power} max_export_to_grid_power_boiler_buffer: {max_export_power_buffer}")
                time.sleep(15)
            except KeyboardInterrupt:
                print("Homeassist state reader terminated by user.")
                break
            except Exception as error:
                print("Unexpected error.", error)
                time.sleep(ERROR_PAUSE_SECONDS)
