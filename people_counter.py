"""
FlickBot — Laptop side (people counter + USB serial command sender)
-------------------------------------------------------------------
Counts how many people are visible on the webcam, applies the occupancy
rule, and sends the resulting ON/OFF command to the ESP32 over USB serial.

This is the LAPTOP lane of the flowchart:
    1. Grab a frame, count people.
    2. Decide a desired command from occupancy ONLY:
         - anyone in the room        -> desired = ON, reset the empty timer
         - room empty for >= 2 min    -> desired = OFF
         - room empty but < 2 min     -> keep the current command (wait)
    3. Send that command (+ the live count) to the ESP32 over serial.
       The ESP32 reads Blynk first and decides whether to obey us, so this
       script does NOT need to know anything about Blynk.

SETUP (run once in your terminal):
    pip install ultralytics opencv-python pyserial

RUN:
    python people_counter.py

Press 'q' in the video window to quit.
"""

import time

import cv2
import serial
import serial.tools.list_ports
from ultralytics import YOLO

# ---------- CONFIG ----------
# COCO class id for "person" is 0.
PERSON_CLASS_ID = 0

# Confidence threshold: ignore detections below this (0.0 - 1.0).
# Raise it (e.g. 0.5) if you get false positives; lower it if it misses people.
CONFIDENCE = 0.4

MODEL_PATH = "yolo11n.pt"   # smallest/fastest; try yolo11s.pt / yolo11m.pt for accuracy
CAMERA_INDEX = 0            # change to 1, 2, ... for other cameras

# --- Serial link to the ESP32 (USB) ---
# Leave SERIAL_PORT = "" to auto-detect. Or set it explicitly, e.g.
#   Windows : "COM3"
#   Linux   : "/dev/ttyUSB0"   (or /dev/ttyACM0)
#   macOS   : "/dev/cu.usbserial-0001"
SERIAL_PORT = ""
BAUD_RATE = 115200          # MUST match Serial.begin(...) in the .ino

# --- Occupancy rule ---
EMPTY_TIMEOUT_SECONDS = 120     # turn OFF after the room is empty this long (2 min)
HEARTBEAT_SECONDS = 1.0         # resend the command at least this often
# ----------------------------


def find_serial_port():
    """Return a likely ESP32 serial port, or None if nothing is plugged in."""
    ports = list(serial.tools.list_ports.comports())
    if not ports:
        return None

    # USB-UART bridge chips commonly found on ESP32 dev boards.
    keywords = (
        "cp210", "ch340", "ch910", "ftdi", "uart",
        "silicon labs", "wchusbserial", "ttyusb", "ttyacm",
    )
    for p in ports:
        haystack = f"{p.device} {p.description} {p.manufacturer}".lower()
        if any(k in haystack for k in keywords):
            return p.device

    # Fall back to the first port available.
    return ports[0].device


def open_serial():
    """Open the serial port. Returns a Serial object, or None if it fails."""
    port = SERIAL_PORT or find_serial_port()

    available = list(serial.tools.list_ports.comports())
    if available:
        print("Detected serial ports:")
        for p in available:
            print(f"   {p.device}  ({p.description})")

    if not port:
        print("WARNING: No serial port found. The counter will still run, "
              "but it won't be able to talk to the ESP32.")
        return None

    try:
        ser = serial.Serial(port, BAUD_RATE, timeout=0.1)
        time.sleep(2.0)            # give the ESP32 a moment after it auto-resets
        ser.reset_input_buffer()
        print(f"Serial connected on {port} @ {BAUD_RATE} baud.")
        return ser
    except serial.SerialException as e:
        print(f"WARNING: Could not open {port} ({e}). "
              "Counter will run without sending commands.")
        return None


def send_command(ser, want_on, count):
    """Send one line to the ESP32: 'ON,<count>' or 'OFF,<count>'.

    The ESP32 parses this as: <STATE>,<people_count>
    STATE is the laptop's *proposed* command; the count is just data the
    ESP32 can forward to Blynk for display.
    """
    if ser is None:
        return False
    line = f"{'ON' if want_on else 'OFF'},{count}\n"
    try:
        ser.write(line.encode("ascii"))
        return True
    except serial.SerialException as e:
        print(f"Serial write failed: {e}")
        return False


def drain_esp32(ser):
    """Print anything the ESP32 sends back (handy for debugging). Non-blocking."""
    if ser is None:
        return
    try:
        while ser.in_waiting:
            msg = ser.readline().decode("ascii", errors="replace").strip()
            if msg:
                print(f"[ESP32] {msg}")
    except serial.SerialException:
        pass


def main():
    # Load a pretrained YOLO model. The weights download automatically the
    # first time you run this.
    model = YOLO(MODEL_PATH)

    cap = cv2.VideoCapture(CAMERA_INDEX)
    if not cap.isOpened():
        print("ERROR: Could not open webcam. Try a different camera index (1, 2, ...).")
        return

    ser = open_serial()

    # --- occupancy state ---
    desired_on = False          # the command we're currently proposing
    empty_since = None          # time.monotonic() when the room became empty (None = occupied)
    last_sent_state = None      # last ON/OFF we actually transmitted
    last_send_time = 0.0        # for the heartbeat

    print("Starting people counter. Press 'q' to quit.")

    try:
        while True:
            ok, frame = cap.read()
            if not ok:
                print("ERROR: Failed to read frame from webcam.")
                break

            # Run detection (classes=[0] -> only people, which is faster).
            results = model(frame, classes=[PERSON_CLASS_ID],
                            conf=CONFIDENCE, verbose=False)

            # Count people and draw boxes.
            person_count = 0
            for box in results[0].boxes:
                person_count += 1
                x1, y1, x2, y2 = map(int, box.xyxy[0])
                conf = float(box.conf[0])
                cv2.rectangle(frame, (x1, y1), (x2, y2), (0, 255, 0), 2)
                cv2.putText(frame, f"{conf:.2f}", (x1, y1 - 6),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 255, 0), 1)

            # ----- OCCUPANCY LOGIC (the laptop lane of the flowchart) -----
            now = time.monotonic()
            remaining = None
            if person_count > 0:
                # Anyone in the room -> ON, reset the empty timer.
                desired_on = True
                empty_since = None
            else:
                # Room is empty: start / continue the timer.
                if empty_since is None:
                    empty_since = now
                elapsed_empty = now - empty_since
                remaining = max(0.0, EMPTY_TIMEOUT_SECONDS - elapsed_empty)
                if desired_on and elapsed_empty >= EMPTY_TIMEOUT_SECONDS:
                    desired_on = False   # empty long enough -> OFF
                # else: keep the current command and wait

            # ----- SEND TO ESP32 (on change, or as a heartbeat) -----
            state_changed = (desired_on != last_sent_state)
            heartbeat_due = (now - last_send_time) >= HEARTBEAT_SECONDS
            if state_changed or heartbeat_due:
                if send_command(ser, desired_on, person_count):
                    last_sent_state = desired_on
                    last_send_time = now

            drain_esp32(ser)

            # ----- On-screen HUD -----
            cv2.putText(frame, f"People in room: {person_count}", (15, 40),
                        cv2.FONT_HERSHEY_SIMPLEX, 1.0, (0, 0, 255), 2)

            cmd_color = (0, 200, 0) if desired_on else (60, 60, 200)
            cv2.putText(frame, f"Command: {'ON' if desired_on else 'OFF'}", (15, 78),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.8, cmd_color, 2)

            if remaining is not None and desired_on:
                cv2.putText(frame, f"Empty - off in {int(remaining)}s", (15, 110),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 165, 255), 2)

            link = "ESP32: connected" if ser is not None else "ESP32: not connected"
            link_color = (0, 200, 0) if ser is not None else (0, 0, 255)
            cv2.putText(frame, link, (15, frame.shape[0] - 15),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.6, link_color, 2)

            cv2.imshow("People Counter (press 'q' to quit)", frame)
            if cv2.waitKey(1) & 0xFF == ord("q"):
                break
    finally:
        cap.release()
        cv2.destroyAllWindows()
        if ser is not None:
            ser.close()
        print("Stopped.")


if __name__ == "__main__":
    main()
