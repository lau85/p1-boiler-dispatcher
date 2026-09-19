import datetime
import json
import requests
import threading
import time
import config
import state

# ESPHome web_server reports "sensor/Boiler temperature" in newer firmware and
# "sensor-boiler_temperature" in older firmware.
TEMPERATURE_SENSOR_IDS = ("sensor/Boiler temperature", "sensor-boiler_temperature")
STREAM_DEADLINE_SECONDS = 90
RETRY_PAUSE_SECONDS = 5

def read_line(response):
    full_response = ""
    for chunk in response.iter_content(chunk_size=1):
        if not chunk:
            continue
        try:
            symbol = chunk.decode("utf-8")
        except UnicodeDecodeError:
            continue
        if '\n' in symbol:
            return full_response
        full_response += symbol

    raise ConnectionError("Boiler event stream closed")

def make_data_object(line):
    if 'data' in line and '{' in line:
        try:
            json_text = line.split(":", 1)[1]
            data_object = json.loads(json_text)
            return data_object if isinstance(data_object, dict) else None
        except:
            return None
    else:
        return None


def read_temperature_value():
    trycount = 5
    while trycount > 0:
        trycount -= 1
        try:
            url = f"{config.BOILER_URL}/events"
            with requests.get(url, stream=True, timeout=(3, 45)) as response:
                if response.status_code == 200:
                    # Pings keep the stream alive, so the socket read timeout alone never fires
                    # when the temperature event is missing. Bound the total wait as well.
                    deadline = time.monotonic() + STREAM_DEADLINE_SECONDS
                    while time.monotonic() < deadline:
                        line = read_line(response)
                        data_object = make_data_object(line)
                        if (data_object is not None
                                and data_object.get('id') in TEMPERATURE_SENSOR_IDS
                                and isinstance(data_object.get('value'), (int, float))):
                            return data_object['value']
                    raise TimeoutError(f"No boiler temperature event within {STREAM_DEADLINE_SECONDS}s")
                elif trycount == 0:
                    print("Failed to retrieve data. Status code:", response.status_code)
        except Exception as error:
            if trycount == 0:
                print(f"Failed to fetch boiler temperature: {error}")
        time.sleep(1)
    return None


def read_average_temperature():
    while True:
        temperature_a = read_temperature_value()
        if temperature_a is None:
            time.sleep(RETRY_PAUSE_SECONDS)
            continue
        print(f"T1 A: {temperature_a}")
        time.sleep(3)
        temperature_b = read_temperature_value()
        if temperature_b is None:
            time.sleep(RETRY_PAUSE_SECONDS)
            continue
        temperature_difference = temperature_b - temperature_a
        print(f"T1 B: {temperature_b} Diff: {temperature_difference}")
        if abs(temperature_difference) < 1:
            return round(temperature_b, 2)
        else:
            time.sleep(10)


class BoilerStateReader(threading.Thread):
    def __init__(self, state):
        super().__init__()
        self.state = state

    def run(self):
        print("Starting temperature reader...")
        while True:
            try:
                temperature = read_average_temperature()
                with self.state.boiler_temperature_lock:
                    self.state.boiler_temperature = temperature
                    self.state.boiler_temperature_time = datetime.datetime.now()
                time.sleep(30)
            except KeyboardInterrupt:
                print("Temperatire reader terminated by user.")
                break
            except Exception as error:
                print("Unexpected error.", error)
                time.sleep(RETRY_PAUSE_SECONDS)
