# FlickBot

An ESP32 that flicks a wall switch with servos, controlled from the Blynk app and a laptop.

- **Blynk override on:** the device stays on and ignores the laptop.
- **Blynk override off:** the device follows the laptop.

## Serial messages

The laptop sends one line per update at 115200 baud: `ON,<count>` or `OFF,<count>`, for example `ON,3`. The count is the number of people detected.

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

## License

MIT. See [LICENSE](LICENSE).
