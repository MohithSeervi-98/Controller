import asyncio
import json
import ssl
import threading
import time

from pathlib import Path
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from pynput.keyboard import Controller as Keyboard
from pynput.mouse import Controller as Mouse

import websockets


# ==========================================
# CONFIGURATION
# ==========================================

HOST = "0.0.0.0"

HTTP_PORT = 8443
WS_PORT = 8765

TOKEN = "CHANGE_THIS_TO_YOUR_OWN_TOKEN"

BASE_DIR = Path(__file__).resolve().parent

CERT_FILE = BASE_DIR / "certs" / "controller.pem"
KEY_FILE = BASE_DIR / "certs" / "controller-key.pem"

WATCHDOG_TIMEOUT = 0.65

FALLBACK_SCREEN_WIDTH = 1470
FALLBACK_SCREEN_HEIGHT = 956

EDGE_MARGIN = 2


# ==========================================
# CONTROLLERS
# ==========================================

keyboard = Keyboard()
mouse = Mouse()

KEYS = {
    "throttle": "w",
    "brake": "s",
    "left": "a",
    "right": "d",
    "up": "e",
    "down": "q"
}

pressed = set()

connected = False
last_input = 0.0

state_lock = threading.RLock()


# ==========================================
# SCREEN VARIABLES
# ==========================================

screen_width = FALLBACK_SCREEN_WIDTH
screen_height = FALLBACK_SCREEN_HEIGHT

center_x = FALLBACK_SCREEN_WIDTH // 2
center_y = FALLBACK_SCREEN_HEIGHT // 2

min_x = EDGE_MARGIN
max_x = FALLBACK_SCREEN_WIDTH - 1 - EDGE_MARGIN


# ==========================================
# AUTOMATIC SCREEN DETECTION
# ==========================================

def detect_screen():

    global screen_width
    global screen_height
    global center_x
    global center_y
    global min_x
    global max_x

    try:

        from AppKit import NSScreen

        frame = NSScreen.mainScreen().frame()

        screen_width = int(
            round(frame.size.width)
        )

        screen_height = int(
            round(frame.size.height)
        )

    except Exception as exc:

        print(
            "Screen detection unavailable:",
            exc
        )

        screen_width = FALLBACK_SCREEN_WIDTH
        screen_height = FALLBACK_SCREEN_HEIGHT

    screen_width = max(2, screen_width)
    screen_height = max(2, screen_height)

    center_x = screen_width // 2
    center_y = screen_height // 2

    min_x = EDGE_MARGIN
    max_x = screen_width - 1 - EDGE_MARGIN


# ==========================================
# MOUSE CENTERING
# ==========================================

def center_mouse():

    mouse.position = (
        center_x,
        center_y
    )

    time.sleep(0.04)

    print(
        f"Mouse centered at {mouse.position}; "
        f"screen={screen_width}x{screen_height}"
    )


# ==========================================
# KEYBOARD RELEASE
# ==========================================

def release_all():

    with state_lock:

        for name in list(pressed):

            try:

                keyboard.release(
                    KEYS[name]
                )

            except Exception:

                pass

            pressed.discard(name)


# ==========================================
# KEY CONTROL
# ==========================================

def set_key(name, down):

    if name not in (
        "throttle",
        "brake",
        "left",
        "right"
    ):

        return

    with state_lock:

        if down:

            # Throttle and brake are mutually exclusive.
            # Left and right steering keys are independent.

            if name in ("throttle", "brake"):

                opposite = (
                    "brake"
                    if name == "throttle"
                    else "throttle"
                )

                if opposite in pressed:

                    keyboard.release(
                        KEYS[opposite]
                    )

                    pressed.discard(opposite)

            if name not in pressed:

                keyboard.press(
                    KEYS[name]
                )

                pressed.add(name)

        elif name in pressed:

            keyboard.release(
                KEYS[name]
            )

            pressed.remove(name)


# ==========================================
# STEERING (GYRO MOUSE)
# ==========================================

def steer(value):

    try:

        value = float(value)

    except (TypeError, ValueError):

        return

    if not (
        float("-inf") < value < float("inf")
    ):

        return

    value = max(
        -1.0,
        min(1.0, value)
    )

    if value < 0:

        x = center_x + round(
            value * (center_x - min_x)
        )

    else:

        x = center_x + round(
            value * (max_x - center_x)
        )

    x = max(
        min_x,
        min(max_x, x)
    )

    mouse.position = (
        x,
        center_y
    )


# ==========================================
# HTTP SERVER
# ==========================================

class Handler(BaseHTTPRequestHandler):

    def do_GET(self):

        if self.path not in (
            "/",
            "/index.html"
        ):

            self.send_error(404)

            return

        try:

            content = (
                BASE_DIR / "index.html"
            ).read_bytes()

            self.send_response(200)

            self.send_header(
                "Content-Type",
                "text/html; charset=utf-8"
            )

            self.send_header(
                "Cache-Control",
                "no-store"
            )

            self.send_header(
                "Content-Length",
                str(len(content))
            )

            self.end_headers()

            self.wfile.write(content)

        except Exception as exc:

            print("HTTP error:", exc)

            self.send_error(500)

    def log_message(self, *_args):

        pass


# ==========================================
# START HTTPS SERVER
# ==========================================

def start_http():

    server = ThreadingHTTPServer(
        (HOST, HTTP_PORT),
        Handler
    )

    context = ssl.SSLContext(
        ssl.PROTOCOL_TLS_SERVER
    )

    context.load_cert_chain(
        str(CERT_FILE),
        str(KEY_FILE)
    )

    server.socket = context.wrap_socket(
        server.socket,
        server_side=True
    )

    print(
        f"Phone interface: https://<your-mac-ip>:{HTTP_PORT}"
    )

    server.serve_forever()


# ==========================================
# WEBSOCKET HANDLER
# ==========================================

async def handler(ws):

    global connected
    global last_input

    authenticated = False

    try:

        auth = json.loads(
            await asyncio.wait_for(
                ws.recv(),
                timeout=10
            )
        )

        if (
            not isinstance(auth, dict)
            or auth.get("token") != TOKEN
        ):

            await ws.close(
                code=1008,
                reason="Authentication failed"
            )

            return

        authenticated = True

        connected = True

        last_input = time.monotonic()

        print(
            "Phone connected and authenticated"
        )

        async for message in ws:

            try:

                data = json.loads(message)

            except (
                json.JSONDecodeError,
                TypeError
            ):

                continue

            if not isinstance(data, dict):

                continue

            last_input = time.monotonic()

            message_type = data.get("type")

            # PEDALS: W / S

            if message_type == "pedal":

                set_key(
                    data.get("name"),
                    bool(data.get("down"))
                )

            # BUTTON STEERING: A / D

            elif message_type == "key":

                set_key(
                    data.get("name"),
                    bool(data.get("down"))
                )

            # GYRO STEERING: MOUSE

            elif message_type == "steer":

                steer(
                    data.get("value", 0)
                )

            # GEARS: E / Q

            elif message_type == "gear":

                name = data.get("name")

                if name in (
                    "up",
                    "down"
                ):

                    keyboard.press(
                        KEYS[name]
                    )

                    keyboard.release(
                        KEYS[name]
                    )

            # RECENTER MOUSE

            elif message_type == "center":

                center_mouse()

                print(
                    "Mouse returned to calibrated centre"
                )

            # HEARTBEAT

            elif message_type == "heartbeat":

                pass

    except websockets.exceptions.ConnectionClosed:

        pass

    except Exception as exc:

        print(
            "Connection ended:",
            exc
        )

    finally:

        if authenticated:

            connected = False

            release_all()

            print(
                "Controls released; steering position preserved"
            )


# ==========================================
# WATCHDOG
# ==========================================

async def watchdog():

    while True:

        await asyncio.sleep(0.1)

        if (
            connected
            and time.monotonic() - last_input >
            WATCHDOG_TIMEOUT
        ):

            release_all()


# ==========================================
# MAIN
# ==========================================

async def main():

    detect_screen()

    center_mouse()

    threading.Thread(
        target=start_http,
        daemon=True
    ).start()

    context = ssl.SSLContext(
        ssl.PROTOCOL_TLS_SERVER
    )

    context.load_cert_chain(
        str(CERT_FILE),
        str(KEY_FILE)
    )

    asyncio.create_task(
        watchdog()
    )

    async with websockets.serve(
        handler,
        HOST,
        WS_PORT,
        ssl=context,
        ping_interval=20,
        ping_timeout=20,
        max_size=4096
    ):

        print("\nRACING CONTROLLER READY")

        print(
            f"Detected logical display: "
            f"{screen_width} x {screen_height}"
        )

        print(
            "Waiting for phone connection..."
        )

        await asyncio.Future()


# ==========================================
# START APPLICATION
# ==========================================

if __name__ == "__main__":

    try:

        asyncio.run(main())

    except KeyboardInterrupt:

        release_all()

        print(
            "\nController stopped; keys released."
        )
