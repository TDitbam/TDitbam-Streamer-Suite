"""Read display-only CPU metrics from a local LibreHardwareMonitor web server."""

import json
import re
from http.client import HTTPConnection, HTTPException


CPU_SENSOR = re.compile(r"/((?:intelcpu|amdcpu|cpu)/\d+)/(temperature|power|clock)/\d+$")
NUMBER_WITH_UNIT = re.compile(r"([+-]?\d+(?:[.,]\d+)?)\s*(°C|W|MHz|GHz)")
MAX_RESPONSE = 1024 * 1024

# Sensor IDs restrict these names to CPU hardware and the expected unit.
METRICS = {
    "temperature": ("cpu_temperature_c", ("cpu package", "core (tdie)", "core (tctl/tdie)"), -50, 150),
    "power": ("cpu_package_power_w", ("cpu package", "package", "cpu package power"), 0, 2000),
    "clock": ("effective_clock_mhz", ("average effective clock", "core effective clocks (average)"), 0, 20000),
}


def _number(node, kind):
    raw = node.get("RawValue")
    if type(raw) in (int, float):
        return raw
    for value in (raw, node.get("Value")):
        if not isinstance(value, str):
            continue
        match = NUMBER_WITH_UNIT.fullmatch(value.strip())
        if not match:
            continue
        number, unit = match.groups()
        units = {"temperature": {"°C": 1}, "power": {"W": 1}, "clock": {"MHz": 1, "GHz": 1000}}
        multiplier = units[kind].get(unit)
        if multiplier is not None:
            return float(number.replace(",", ".")) * multiplier
    return None


def parse_libre_sensors(tree):
    """Match package metrics for CPU 0 and reject unrelated sensors and estimated clocks."""
    sensors = {kind: {} for kind in METRICS}
    if not isinstance(tree, dict):
        return {}
    pending = [tree]
    while pending:
        node = pending.pop()
        if not isinstance(node, dict):
            continue
        children = node.get("Children")
        if isinstance(children, list):
            pending.extend(reversed(children))
        sensor_id = node.get("SensorId")
        label = node.get("Text")
        if not isinstance(sensor_id, str) or not isinstance(label, str):
            continue
        match = CPU_SENSOR.fullmatch(sensor_id)
        if not match:
            continue
        package, kind = match.groups()
        if not package.endswith("/0"):
            continue
        _, labels, minimum, maximum = METRICS[kind]
        label = " ".join(label.casefold().split())
        if label in labels:
            value = _number(node, kind)
            if value is not None and minimum <= value <= maximum:
                sensors[kind].setdefault(label, value)

    results = {}
    for kind, (metric, labels, _, _) in METRICS.items():
        for label in labels:
            if label in sensors[kind]:
                results[metric] = sensors[kind][label]
                break
    return results


def read_libre_sensors():
    # Literal loopback socket. HTTPConnection does not follow redirects or use proxies.
    connection = HTTPConnection("127.0.0.1", 8085, timeout=0.35)
    try:
        connection.request("GET", "/data.json")
        with connection.getresponse() as response:
            if response.status != 200:
                return {}, "LibreHardwareMonitor unavailable"
            body = response.read(MAX_RESPONSE + 1)
        if len(body) > MAX_RESPONSE:
            return {}, "LibreHardwareMonitor response invalid"
        metrics = parse_libre_sensors(json.loads(body))
        return metrics, "LibreHardwareMonitor" if metrics else "No supported CPU sensors in LibreHardwareMonitor"
    except (OSError, HTTPException):
        return {}, "LibreHardwareMonitor unavailable"
    except (ValueError, RecursionError):
        return {}, "LibreHardwareMonitor response invalid"
    finally:
        connection.close()
