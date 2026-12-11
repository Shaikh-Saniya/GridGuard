# Hardware

## ESP32 telemetry node

The reference edge device samples sensors and posts JSON to
`POST /api/v1/telemetry`. The wiring diagram is available as
[esp32-diagram.html](esp32-diagram.html).

| Sensor | Measurement | Interface | Notes |
|---|---|---|---|
| DS18B20 | Transformer temperature | GPIO 4 (OneWire) | Range -55 °C to +125 °C |
| DHT22 | Ambient temperature and humidity | GPIO 15 (digital) | 0–100 % RH |
| SW-420 | Mechanical vibration | GPIO 14 (digital interrupt) | Binary motion events |
| ACS712 (30 A) | Load current | ADC GPIO 34 | 0–30 A |
| AC voltage module | Grid voltage | ADC GPIO 35 | 0–250 V AC |

Example payload:

```json
{
  "transformer_id": "TX-101",
  "temperature": 68.4,
  "ambient_temperature": 32.7,
  "humidity": 54.0,
  "vibration": 2.35,
  "current": 156.8,
  "voltage": 230.0,
  "power_factor": 0.95
}
```

The development simulator and CSV replay paths produce the same contract, so
downstream scoring, alerting and WebSockets behave identically with or without
physical hardware.

## Motor node

The motor module uses its own ingest contract at
`POST /api/v1/motor/ingest`. Motor sensor wiring and calibration are described
by the ported Devices & Sensors page and the motor configuration in
`backend/app/modules/motor/motor_config.yaml`.

For ESP32 LIVE data, send the ISO-8601 UTC timestamp, `motor_id="motor-A"`,
`source="LIVE"`, `run_id`, and the motor sensor fields defined by
`backend/app/modules/motor/schemas/ingest.py`. The device must target the
backend computer's LAN IPv4 address (not `localhost`). The ESP32 firmware is
not included in this repository, so its sampling interval and configured URL
must be verified on the device.
