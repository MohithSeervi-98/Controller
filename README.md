# Phone Racing Controller

Turn an Android phone into a wireless controller for a racing simulator running on a Mac. The phone's orientation sensor provides gyro steering, while an alternate button HUD provides steering and pedal controls. The Mac runs a small Python server that translates phone input into mouse and keyboard events.

> **Platform note:** This project is currently designed for macOS as the host computer and an Android phone as the controller. It has been developed and tested around LibreCorsa, but the input mapping can work with other games that accept the same mouse and keyboard controls.

## Features

- **Gyro steering:** Rotate the phone to steer. The phone's orientation is converted into horizontal mouse movement on the Mac.
- **Button steering:** Use circular left/right buttons instead of gyro steering.
- **Throttle and brake:** On-screen pedals send keyboard inputs.
- **Gear controls:** Gear up and gear down buttons send keyboard inputs.
- **Mode switch:** Switch between gyro and button HUDs.
- **Safety watchdog:** Releases held keys if controller input stops arriving.
- **Wireless connection:** The phone and Mac communicate over the same local Wi-Fi network using HTTPS and secure WebSockets.

## How it works

1. The browser on the phone reads device orientation and button presses.
2. It sends controller messages to the Python server on the Mac over a secure WebSocket connection.
3. Python uses `pynput` to generate mouse and keyboard input for the game.
4. In gyro mode, the phone's rotation controls the horizontal mouse position; the game interprets that mouse movement as steering.

### Default button mapping

| Controller input | Mac keyboard/mouse input |
| --- | --- |
| Throttle | `W` |
| Brake | `S` |
| Steer left (button mode) | `A` |
| Steer right (button mode) | `D` |
| Gear up | `E` |
| Gear down | `Q` |
| Gyro steering | Horizontal mouse movement |

## Requirements

- A Mac running a recent version of macOS
- Python 3.10 or newer
- An Android phone with a modern browser (Chrome recommended)
- Both devices connected to the same Wi-Fi network
- LibreCorsa or another game configured for the keyboard/mouse mappings above
- OpenSSL (available by default on most macOS installations)

## Setup on your Mac

### 1. Download the project

Clone the repository or download it as a ZIP, then open Terminal in the project folder:

```bash
git clone https://github.com/MohithSeervi-98/Controller.git
cd Controller
```

### 2. Create a Python environment and install dependencies

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
pip install -r requirements.txt
```

### 3. Create local HTTPS certificates

The phone browser needs a trusted HTTPS origin for sensor access, and the WebSocket connection also uses TLS. Each person should generate their **own** local certificate authority and server certificate. Do not copy another user's private key or certificate files.

Run these commands from the project folder. The first command attempts to detect the Mac's Wi-Fi IP address; if it is blank, find the Mac's local IPv4 address in System Settings and set `MAC_IP` manually.

```bash
mkdir -p certs
MAC_IP=$(ipconfig getifaddr en0)
echo "Mac IP: $MAC_IP"

# Create a local certificate authority (keep rootCA.key private).
openssl genrsa -out certs/rootCA.key 4096
openssl req -x509 -new -nodes -key certs/rootCA.key \
  -sha256 -days 3650 -out rootCA.crt \
  -subj "/CN=Phone Racing Controller Local CA"

# Create a server certificate whose subject alternative name matches the Mac IP.
openssl genrsa -out certs/controller-key.pem 2048
openssl req -new -key certs/controller-key.pem \
  -out certs/controller.csr -subj "/CN=$MAC_IP"
cat > certs/server.ext <<EOF
basicConstraints=CA:FALSE
keyUsage=digitalSignature,keyEncipherment
extendedKeyUsage=serverAuth
subjectAltName=IP:$MAC_IP
EOF
openssl x509 -req -in certs/controller.csr \
  -CA rootCA.crt -CAkey certs/rootCA.key -CAcreateserial \
  -out certs/controller.pem -days 825 -sha256 \
  -extfile certs/server.ext
```

If your Mac's IP changes, regenerate the server certificate with the new IP and install/use the corresponding CA certificate as needed. The Python server expects `certs/controller.pem` and `certs/controller-key.pem`.

### 4. Trust the local CA certificate on Android

Transfer `rootCA.crt` from the Mac to your phone. On Android, open the security settings and install it as a **CA certificate** (the exact menu wording varies by Android version and manufacturer). Then open Chrome and visit the controller URL shown by the Python server. Android may require you to set a screen lock before allowing a CA certificate to be installed.

Only install certificates you generated and trust yourself. This local CA is for this controller setup, not general internet browsing.

### 5. Set your own connection token

Open both `controller.py` and `index.html`. Find the `TOKEN` constant in each file and replace its value with the same unique string. For example:

```python
TOKEN = "put-your-own-long-random-string-here"
```

```javascript
const TOKEN = "put-your-own-long-random-string-here";
```

The values must match exactly. This token is a basic connection check, not strong security: a token used by browser JavaScript can be inspected by the browser user. Keep the controller restricted to a trusted local network and do not expose its ports to the public internet.

### 6. Allow macOS input permissions

The first time you run the controller, macOS may block simulated mouse and keyboard input. Open **System Settings → Privacy & Security → Accessibility** and allow the terminal application (or the Python application/IDE you use) to control your Mac. Restart the terminal or application after changing permissions if necessary.

### 7. Start the controller

With the virtual environment activated, run:

```bash
python controller.py
```

The terminal prints `RACING CONTROLLER READY` and the detected screen resolution. It also prints the HTTPS address format. Find your Mac's local IP address and open this URL on the phone:

```text
https://YOUR_MAC_IP:8443
```

Keep the Python process running while playing. The phone and Mac must remain on the same Wi-Fi network.

## Changing the gyro axis

The default and currently selected steering axis is **Beta**. In `index.html`, find this line inside `handleOrientation(event)`:

```javascript
const gamma = event.beta;
```

Change only the property after `event.` to experiment with the other orientation axes:

```javascript
const gamma = event.alpha; // Alpha axis
const gamma = event.beta;  // Beta axis (default)
const gamma = event.gamma; // Gamma axis
```

Use only one of these lines at a time. The variable name `gamma` on the left is just the existing internal variable name; the selected sensor axis is determined by the property on the right. The sensor validation immediately below this line checks whichever axis you select.

## Troubleshooting

- **Phone cannot connect:** Confirm the Mac server is running, both devices are on the same Wi-Fi, and the URL uses the Mac's current local IP.
- **Connection stays waiting:** Check that the router does not enable AP/client isolation, and allow incoming connections for Python in the macOS firewall.
- **Certificate warning or secure connection failure:** Confirm `rootCA.crt` is installed on Android and the server certificate's IP address matches the IP in the phone URL. Recreate the server certificate if the Mac IP changed.
- **No mouse/keyboard response:** Check macOS Accessibility permissions for the app running Python.
- **Controls remain pressed or input behaves unexpectedly:** Stop the controller with `Ctrl+C`, then restart it. The watchdog is intended to release held keys when input stops.
- **Authentication failed:** Make sure the `TOKEN` values in `controller.py` and `index.html` are identical.

## Project files

```text
Controller/
├── index.html          # Controller interface and browser-side sensor logic
├── controller.py       # HTTPS/WebSocket server and Mac input handling
├── requirements.txt    # Python dependencies
├── .gitignore          # Excludes local environments and TLS material
└── README.md           # Setup and usage instructions
```

The `certs/` directory, `rootCA.crt`, private keys, and Python virtual environment are generated locally and intentionally not committed.

## Contributions and AI assistance

The project idea, requirements, iterative testing, and feedback came from the project owner. ChatGPT was used as a coding and debugging assistant during implementation. The owner tested the controller, identified issues, guided changes, and checked the resulting behavior.

## Safety

This controller can generate keyboard and mouse input on the host Mac. Run it only on a trusted private network, keep your private CA and server keys private, and do not port-forward the controller ports (`8443` and `8765`) to the internet.
