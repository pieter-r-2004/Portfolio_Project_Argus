#include <Arduino.h>

namespace {
constexpr unsigned long kSerialBaud = 115200;
constexpr unsigned long kStatusIntervalMs = 1000;
unsigned long lastStatusMs = 0;
}

void setup() {
    Serial.begin(kSerialBaud);
    // Initialize your sensors and other hardware here.
}

void loop() {
    const unsigned long now = millis();
    if (now - lastStatusMs >= kStatusIntervalMs) {
        lastStatusMs = now;
        Serial.printf("ARGUS ESP32-S3 ready | uptime: %lu s\n", now / 1000UL);
    }

    // Add your application logic here.
    delay(1);
}
