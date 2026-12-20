/*
  PORTABLE DENTAL TRAINING UNIT
  Arduino Mega 2560 - USB Dashboard + HC-05 Bluetooth

  USB Serial (PC Dashboard): Serial @ 9600
  HC-05: Serial1 @ 9600 (Mega RX1=19, TX1=18)

  Commands:
  W1/W0, A1/A0, B1/B0, S1/S0, L1/L0
  D:0..255, OFF, Q, H

  B1/B0 = combined WATER + AIR demand.
  Tank float logic: LOW = FULL.
*/

#include <Wire.h>
#include <LiquidCrystal_I2C.h>

LiquidCrystal_I2C lcd(0x27, 16, 2);

// Pin configuration
const byte FOOT_PEDAL = 2;
const byte SUCTION_MOSFET = 3;
const byte SUCTION_BUTTON = 4;

const byte WATER_MOSFET = 5;
const byte AIR_MOSFET = 6;
const byte WATER_FLOAT = 7;

const byte LED_BUTTON = 8;
const byte LED_DRIVER = 9;
const byte WASTE_FLOAT = 10;
const byte DRILL_PWM = 11;

// Timers
const unsigned long LED_TIME = 20000UL;
const unsigned long LCD_INTERVAL = 500UL;
const unsigned long TELEMETRY_INTERVAL = 1000UL;

// System states
bool remoteWater = false;
bool remoteAir = false;
bool suctionState = false;
bool ledState = false;

byte drillSpeed = 0;

unsigned long ledStartTime = 0;
unsigned long lastLCDUpdate = 0;
unsigned long lastTelemetry = 0;

bool previousSuctionButton = HIGH;
bool previousLEDButton = HIGH;

String usbBuffer = "";
String btBuffer = "";

// Tank sensors
bool waterTankFull() {
  return digitalRead(WATER_FLOAT) == LOW;
}

bool wasteTankFull() {
  return digitalRead(WASTE_FLOAT) == LOW;
}

bool pedalPressed() {
  return digitalRead(FOOT_PEDAL) == LOW;
}

// Turn all software-controlled outputs OFF
void allOutputsOff() {
  remoteWater = false;
  remoteAir = false;
  suctionState = false;
  ledState = false;
  drillSpeed = 0;

  digitalWrite(WATER_MOSFET, LOW);
  digitalWrite(AIR_MOSFET, LOW);
  digitalWrite(SUCTION_MOSFET, LOW);
  digitalWrite(LED_DRIVER, LOW);

  analogWrite(DRILL_PWM, 0);
}

// Update all outputs
void updateOutputs() {

  bool pedal = pedalPressed();

  // Water: pedal or Bluetooth/USB request,
  // but only when water tank reads FULL
  bool waterDemand = pedal || remoteWater;
  bool waterOutput = waterDemand && waterTankFull();

  // Air: pedal or remote request
  bool airOutput = pedal || remoteAir;

  digitalWrite(
    WATER_MOSFET,
    waterOutput ? HIGH : LOW
  );

  digitalWrite(
    AIR_MOSFET,
    airOutput ? HIGH : LOW
  );

  // Suction stops when waste tank is FULL
  bool suctionOutput =
    suctionState && !wasteTankFull();

  digitalWrite(
    SUCTION_MOSFET,
    suctionOutput ? HIGH : LOW
  );

  // Curing LED driver control
  digitalWrite(
    LED_DRIVER,
    ledState ? HIGH : LOW
  );

  // Mini drill PWM
  analogWrite(DRILL_PWM, drillSpeed);
}

// Send status to one communication port
void sendStatus(Stream &port) {

  port.print("STAT");

  port.print(",WATER=");
  port.print(digitalRead(WATER_MOSFET) == HIGH ? 1 : 0);

  port.print(",AIR=");
  port.print(digitalRead(AIR_MOSFET) == HIGH ? 1 : 0);

  port.print(",SUCTION=");
  port.print(digitalRead(SUCTION_MOSFET) == HIGH ? 1 : 0);

  port.print(",DRILL=");
  port.print(drillSpeed);

  port.print(",LED=");
  port.print(ledState ? 1 : 0);

  port.print(",WATER_FLOAT=");
  port.print(waterTankFull() ? 1 : 0);

  // Original app convention: 0 = waste FULL
  port.print(",WASTE_FLOAT=");
  port.print(wasteTankFull() ? 0 : 1);

  port.print(",PEDAL=");
  port.println(pedalPressed() ? 1 : 0);
}

// Send status to USB and Bluetooth
void sendStatusBoth() {
  sendStatus(Serial);
  sendStatus(Serial1);
}

// Process commands from either port
void processCommand(String cmd, Stream &replyPort) {

  cmd.trim();
  cmd.toUpperCase();

  if (cmd == "W1") {
    remoteWater = true;
  }

  else if (cmd == "W0") {
    remoteWater = false;
  }

  else if (cmd == "A1") {
    remoteAir = true;
  }

  else if (cmd == "A0") {
    remoteAir = false;
  }

  else if (cmd == "B1") {
    remoteWater = true;
    remoteAir = true;
  }

  else if (cmd == "B0") {
    remoteWater = false;
    remoteAir = false;
  }

  else if (cmd == "S1") {
    suctionState = true;
  }

  else if (cmd == "S0") {
    suctionState = false;
  }

  else if (cmd == "L1") {
    ledState = true;
    ledStartTime = millis();
  }

  else if (cmd == "L0") {
    ledState = false;
  }

  else if (cmd.startsWith("D:")) {
    int value = cmd.substring(2).toInt();
    drillSpeed = constrain(value, 0, 255);
  }

  else if (cmd == "OFF") {
    allOutputsOff();
  }

  else if (cmd == "Q") {
    updateOutputs();
    sendStatus(replyPort);
    return;
  }

  else if (cmd == "H") {
    sendStatus(replyPort);
    return;
  }

  updateOutputs();
  sendStatus(replyPort);
}

// Read incoming serial data
void readPort(Stream &port, String &buffer) {

  while (port.available()) {

    char c = port.read();

    if (c == '\n' || c == '\r') {

      if (buffer.length() > 0) {
        processCommand(buffer, port);
        buffer = "";
      }

    } else if (buffer.length() < 30) {

      buffer += c;
    }
  }
}

// Read local push buttons
void readLocalButtons() {

  // Suction button
  bool currentSuction = digitalRead(SUCTION_BUTTON);

  if (previousSuctionButton == HIGH &&
      currentSuction == LOW) {

    suctionState = !suctionState;

    updateOutputs();
    sendStatusBoth();

    delay(40);
  }

  previousSuctionButton = currentSuction;

  // LED button
  bool currentLED = digitalRead(LED_BUTTON);

  if (previousLEDButton == HIGH &&
      currentLED == LOW) {

    ledState = !ledState;

    if (ledState) {
      ledStartTime = millis();
    }

    updateOutputs();
    sendStatusBoth();

    delay(40);
  }

  previousLEDButton = currentLED;
}

// Curing LED automatic OFF timer
void checkLEDTimer() {

  if (ledState &&
      millis() - ledStartTime >= LED_TIME) {

    ledState = false;

    updateOutputs();
    sendStatusBoth();
  }
}

// Update LCD tank information
void updateLCD() {

  if (millis() - lastLCDUpdate < LCD_INTERVAL) {
    return;
  }

  lastLCDUpdate = millis();

  lcd.setCursor(0, 0);
  lcd.print("WATER: ");
  lcd.print(waterTankFull() ? "FULL    " : "NOT FULL");

  lcd.setCursor(0, 1);
  lcd.print("WASTE: ");
  lcd.print(wasteTankFull() ? "FULL    " : "NOT FULL");
}

// Arduino setup
void setup() {

  pinMode(FOOT_PEDAL, INPUT_PULLUP);
  pinMode(SUCTION_BUTTON, INPUT_PULLUP);
  pinMode(LED_BUTTON, INPUT_PULLUP);

  pinMode(WATER_FLOAT, INPUT_PULLUP);
  pinMode(WASTE_FLOAT, INPUT_PULLUP);

  pinMode(WATER_MOSFET, OUTPUT);
  pinMode(AIR_MOSFET, OUTPUT);
  pinMode(SUCTION_MOSFET, OUTPUT);
  pinMode(LED_DRIVER, OUTPUT);
  pinMode(DRILL_PWM, OUTPUT);

  allOutputsOff();

  // USB Dashboard
  Serial.begin(9600);

  // HC-05 Bluetooth
  Serial1.begin(9600);

  // LCD
  Wire.begin();

  lcd.init();
  lcd.backlight();
  lcd.clear();

  lcd.setCursor(0, 0);
  lcd.print("PORTABLE DENTAL");

  lcd.setCursor(0, 1);
  lcd.print("SYSTEM READY");

  delay(1500);
  lcd.clear();

  updateOutputs();
  sendStatusBoth();

  Serial.println("DENTAL UNIT READY - USB DASHBOARD");
}

// Main loop
void loop() {

  // Read PC Dashboard over USB
  readPort(Serial, usbBuffer);

  // Read HC-05 Bluetooth
  readPort(Serial1, btBuffer);

  // Local controls and timers
  readLocalButtons();
  checkLEDTimer();

  // Refresh outputs and LCD
  updateOutputs();
  updateLCD();

  // Periodic status telemetry
  if (millis() - lastTelemetry >= TELEMETRY_INTERVAL) {

    lastTelemetry = millis();

    sendStatusBoth();
  }
}
