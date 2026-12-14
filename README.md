# FlickBot

A smart light switch that knows if anyone is in the room. A laptop with a webcam counts the people, and an ESP32 with two servos flicks the wall switch:

- **Someone is in the room:** the light turns on.
- **The room has been empty for 2 minutes:** the light turns off.

The wait stops the light from going off when the camera misses someone for a moment. The light can also be forced on from the Blynk phone app.

![How FlickBot decides](docs/flowchart.svg)

## The two parts

| File | Runs on | What it does |
|---|---|---|
| `people_counter.py` | Laptop | Counts people with the YOLO detection model and sends ON or OFF over USB |
| `flickbot_blynk` | ESP32 | Moves the switch, reads the Blynk override and reports to the app |

## Run it

1. Set up the ESP32 (see Settings below), upload `flickbot_blynk` and leave it connected to the laptop by USB.
2. Close the Arduino Serial Monitor, because only one program can use the USB port.
3. `pip install -r requirements.txt`
4. `python people_counter.py`. The first run downloads the YOLO model.
5. Press `q` in the video window to stop.

If it picks the wrong USB port, set `SERIAL_PORT` at the top of the script. Change `EMPTY_TIMEOUT_SECONDS` to wait longer or shorter.

The laptop sends one line per update at 115200 baud, such as `ON,3` for three people. When the Blynk override is on, the ESP32 ignores the laptop.

## Pins

| Part | GPIO |
|---|---|
| Servo (clockwise) | 13 |
| Servo (counter-clockwise) | 12 |
| Status LED | 2 |

## Blynk

| Virtual pin | Use |
|---|---|
| V0 | Override switch |
| V1 | People count |
| V2 | Device state |

Libraries: **Blynk**, **ESP32Servo**.

## Settings

Copy `secrets.example.h` to `secrets.h` and fill in your Blynk template ID, Blynk token and WiFi details. Git ignores `secrets.h`.

## Status

I cleaned up the code for this repo. This version compiles, but it has not been tested on the real hardware since then.

## License

MIT. See [LICENSE](LICENSE). The YOLO model and the `ultralytics` package are installed separately and have their own AGPL-3.0 license.
