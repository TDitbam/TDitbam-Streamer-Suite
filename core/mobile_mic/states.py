"""Mobile Microphone connection states, failure reasons and timing constants."""

# Modes that use USB ADB first and Wi-Fi only as the fallback.
USB_FIRST_MODES = ("usb", "auto", "usb_tcpip")

DISCONNECTED = "Disconnected"
DETECTING = "Detecting Device"
WAITING_AUTH = "Waiting for Authorization"
USB_CONNECTED = "USB Connected"
DETECTING_IP = "Detecting IP Address"
ENABLING_TCPIP = "Enabling TCP/IP"
CONNECTING_WIRELESS = "Connecting Wireless"
WIRELESS_CONNECTED = "Wireless Connected"
STARTING = "Starting Audio"
STREAMING = "Streaming"
RECONNECTING = "Reconnecting"
USB_SETUP_REQUIRED = "USB Setup Required"
ERROR = "Error"
CONNECTED_STATES = (USB_CONNECTED, WIRELESS_CONNECTED)
ALL_STATES = (DISCONNECTED, DETECTING, WAITING_AUTH, USB_CONNECTED, DETECTING_IP, ENABLING_TCPIP,
              CONNECTING_WIRELESS, WIRELESS_CONNECTED, STARTING, STREAMING, RECONNECTING,
              USB_SETUP_REQUIRED, ERROR)

# Failure reasons shown to the user (translated by the GUI).
NO_USB_DEVICE = "No USB Device Found"
USB_DEBUGGING_OFF = "USB Debugging Not Enabled"
AUTH_REQUIRED = "USB Authorization Required"
IP_NOT_FOUND = "Device IP Address Not Found"
TCPIP_FAILED = "TCP/IP Activation Failed"
MULTIPLE_DEVICES = "Multiple Devices Detected"
DEVICE_MISMATCH = "Different Device Detected"
ADB_UNAVAILABLE = "ADB Not Available"
CANCELLED = "Operation Cancelled"
RECONNECT_LIMIT = "Reconnect Limit Reached"

USB_TO_WIFI_STEPS = (
    "Detect USB Device",
    "Check USB Authorization",
    "Detect Device IP Address",
    "Enable ADB TCP/IP",
    "Wait for ADB Transport",
    "Connect via Wi-Fi",
    "Verify Wireless Connection",
    "Save Device Information",
    "Ready to Start Microphone",
)

STREAMING_GRACE_S = 3.0
FAILOVER_POLL_S = 1.0  # USB <-> Wi-Fi check while Wi-Fi backup is on
STANDBY_RETRY_S = 15.0  # how often a missing Wi-Fi standby is retried
TCPIP_SETTLE_S = 8.0  # adbd restarts after "adb tcpip": USB drops briefly
USB_RETURN_S = 15.0  # longest wait for USB after "adb tcpip" before audio starts
QUICK_CONNECT_S = 3
DEVICE_POLL_STREAMING_S = 5.0
DEVICE_POLL_IDLE_S = 10.0
USB_WATCH_S = 3.0  # look for a newly plugged cable between retries and after giving up
METRICS_POLL_S = 2.0
WATCHDOG_MISSES = 2
BACKOFF_STEPS = (1, 2, 5, 10, 20, 30)
AUTH_WAIT_S = 60
LOG_LIMIT = 400


def backoff_delay(attempt):
    """Seconds before reconnect ``attempt`` (1-based): 1, 2, 5, ... max 30."""
    index = max(0, min(attempt - 1, len(BACKOFF_STEPS) - 1))
    return BACKOFF_STEPS[index]


class OperationFailed(Exception):
    def __init__(self, reason, detail=""):
        super().__init__(reason)
        self.reason = reason
        self.detail = detail
