/*
 * FlickBot - ESP32 smart switch controller (Blynk + USB serial)
 * -------------------------------------------------------------
 * Control logic (matches the flowchart - ESP32 is the boss):
 * The laptop (people counter) sends a PROPOSED command over USB serial.
 * The ESP32 reads the Blynk app FIRST and decides whether to obey:
 * - Blynk override switch = ON  -> device ON, ignore the laptop
 * - Blynk override switch = OFF -> follow the laptop's command
 * The ESP32 also reports the people count and device state back to Blynk.
 *
 * NOTE: this version replaces the old built-in web page. Control now comes
 * from the Blynk app + the laptop, so the WebServer is no longer needed.
 *
 * Libraries needed (Arduino Library Manager):
 * - ESP32Servo
 * - Blynk   (by Volodymyr Shymanskyy)
 *
 * Serial protocol from the laptop @ 115200 baud, one line per update:
 * ON,<count>\n      e.g. "ON,3"
 * OFF,<count>\n     e.g. "OFF,0"
 */

// ---- Blynk template info: copy these from your Blynk device "Device Info" ----
#include "secrets.h"
#define BLYNK_TEMPLATE_NAME "FlickBot"
// BLYNK_AUTH_TOKEN is defined in secrets.h
// (BLYNK_PRINT is intentionally left undefined so the USB serial line stays
//  clean for the laptop protocol above.)

#include <WiFi.h>
#include <WiFiClient.h>
#include <BlynkSimpleEsp32.h>
#include <ESP32Servo.h>

// ---------- CONFIG ----------
const char* ssid     = SECRET_WIFI_SSID;
const char* password = SECRET_WIFI_PASSWORD;

// GPIO pins for ESP32 servos
const int SERVO_PIN_CW  = 13;
const int SERVO_PIN_CCW = 12;
const int LED_PIN       = 2;  // built-in LED (status)

const int ANGLE_ON   = 120; // arm position that flicks switch ON
const int ANGLE_OFF  = 60;  // arm position that flicks switch OFF

// Virtual pins in the Blynk app:
#define VPIN_OVERRIDE  V0      // app SWITCH: ON = force device on (manual override)
#define VPIN_COUNT     V1      // app DISPLAY: live people count
#define VPIN_STATE     V2      // app LED/DISPLAY: device ON(1)/OFF(0)

const unsigned long REPORT_INTERVAL_MS = 2000; // how often to push data to Blynk
// ----------------------------

Servo servoCW;
Servo servoCCW;
BlynkTimer timer;

bool blynkOverrideOn = false; // from the Blynk app (V0)
bool laptopWantsOn   = false; // last command parsed from the laptop
int  peopleCount     = 0;     // last count parsed from the laptop
bool isOn            = false; // actual current device state

// Forward declarations
void applyState(bool on);
void decideAndApply();
void readLaptop();
void reportToBlynk();

// --- Blynk: app sends the override switch (V0) ---
BLYNK_WRITE(VPIN_OVERRIDE) {
  blynkOverrideOn = (param.asInt() == 1);
  decideAndApply(); // react immediately
}

// --- Blynk: on (re)connect, pull the current app state so we're in sync ---
BLYNK_CONNECTED() {
  Blynk.syncVirtual(VPIN_OVERRIDE);
}

// Move the servos + LED only when the state actually changes.
void applyState(bool on) {
  if (on == isOn) return;
  isOn = on;
  
  int targetAngle = on ? ANGLE_ON : ANGLE_OFF;
  
  // Symmetrical opposite movement
  servoCW.write(targetAngle);
  servoCCW.write(180 - targetAngle);
  
  digitalWrite(LED_PIN, on ? HIGH : LOW);
}

// The core decision: Blynk first, then the laptop.
void decideAndApply() {
  bool finalOn = blynkOverrideOn ? true : laptopWantsOn;
  applyState(finalOn);
}

// Read laptop command lines (non-blocking: only when a full line is waiting).
void readLaptop() {
  while (Serial.available()) {
    String line = Serial.readStringUntil('\n');
    line.trim();
    if (line.length() == 0) continue;

    int comma = line.indexOf(',');
    String state = (comma >= 0) ? line.substring(0, comma) : line;
    state.trim();

    if (comma >= 0) {
      peopleCount = line.substring(comma + 1).toInt();
    }

    if (state.equalsIgnoreCase("ON"))       laptopWantsOn = true;
    else if (state.equalsIgnoreCase("OFF")) laptopWantsOn = false;

    decideAndApply();
  }
}

// Push the latest data up to the Blynk app.
void reportToBlynk() {
  Blynk.virtualWrite(VPIN_COUNT, peopleCount);
  Blynk.virtualWrite(VPIN_STATE, isOn ? 1 : 0);
}

void setup() {
  Serial.begin(115200);
  Serial.setTimeout(50); // keep readStringUntil() snappy
  delay(200);

  // Allow PWM signal range
  servoCW.setPeriodHertz(50);
  servoCCW.setPeriodHertz(50);
  
  // Attach servos
  servoCW.attach(SERVO_PIN_CW, 500, 2400);
  servoCCW.attach(SERVO_PIN_CCW, 500, 2400);

  // Start in OFF position
  servoCW.write(ANGLE_OFF);
  servoCCW.write(180 - ANGLE_OFF);
  
  pinMode(LED_PIN, OUTPUT);
  digitalWrite(LED_PIN, LOW);

  // Blynk.begin() also connects WiFi and blocks until both are up.
  Blynk.begin(BLYNK_AUTH_TOKEN, ssid, password);

  timer.setInterval(REPORT_INTERVAL_MS, reportToBlynk);
}

void loop() {
  Blynk.run();      // keep Blynk alive + handle incoming app commands
  timer.run();      // periodic reporting to the app
  readLaptop();     // parse laptop serial commands and re-decide
}