
Nixie Clock NTP-to-GPS Time Emulator

An open-source NMEA-0183 ($GPRMC) GPS emulator designed to synchronize vintage Nixie tube clocks (specifically tested on the PV Electronics "Dink" Nixie Clock) using accurate network time (NTP) over Wi-Fi or Ethernet.
Instead of emulating complex 60kHz AM atomic radio signals (WWVB/MSF/DCF) or relying on indoor satellite reception, this project feeds valid, checksummed $GPRMC serial sentences directly into the clock's GPS receiver input once per second.

📁 Repository Structure

Each hardware platform has its own standalone directory containing a self-contained main.py script:
├── picow/           # Raspberry Pi Pico W (Headless Wi-Fi NTP-to-GPS)
├── picow-screen/    # Raspberry Pi Pico W + 0.91" I2C OLED Telemetry Display
└── rpi3/            # Raspberry Pi 3 / Linux (pigpio DMA Waveform + systemd service)

⚡ Important Hardware Note: Serial Polarity Inversion

Many Nixie clock kits (including the PV Electronics Dink) include an onboard NPN transistor inverter stage (e.g., Q18 / MPSA42) on the GPS IN pin to accept legacy RS-232 GPS mice (such as the Globalsat BR-355).
• Standard TTL UART idles HIGH (3.3V / 5V) and pulses LOW (0V).
• Inverted TTL UART idles LOW (0V) and pulses HIGH (3.3V / 5V).
All scripts in this repository include an INVERT_SERIAL toggle (True by default) that uses hardware-timed PIO state machines (Pico W) or DMA waveforms (pigpio on Pi 3) to output clean inverted TTL natively—allowing direct connection to the clock's GPS IN pin with zero external inverter hardware.

🛠️ Clock Configuration (PV Electronics Dink)

Configure your clock's internal parameters to listen for 9600-baud NMEA GPS data:
1. Hold SET for 5 seconds to enter the configuration menu (00-XX-99).
2. Parameter 12 (Time Source): Set to 4 (GPS).
3. Parameter 13 (Baud Rate): Set to 1 (9600 bps).
4. Parameters 14–17 (Timezone & DST): Set your local UTC offset and DST preference (the emulator always transmits pure UTC time per NMEA-0183 standards).

🚀 Platform Setup Guides


1. picow/ — Headless Raspberry Pi Pico W

Pulls UTC time via NTP over Wi-Fi and uses an RP2040 PIO state machine to output hardware-timed inverted 9600-baud serial on GP0.
• Wiring:
	• GP0 (Pin 1) → Clock GPS IN (recommended: add a 1kΩ series protection resistor)
	• GND (Pin 38) → Clock GND
	• VSYS (Pin 39) → Dedicated 5V supply (or 12V-to-5V buck converter tapped before the clock's 7805 regulator; do not power from the clock's 50mA mini-DIN 5V pin)
• Setup:
	1. Edit WIFI_SSID, WIFI_PASSWORD, and NTP_SERVER in picow/main.py.
	2. Save as main.py on the Pico W root filesystem.

2. picow-screen/ — Raspberry Pi Pico W + 0.91" OLED

Adds live telemetry to a 128×32 SSD1306 I2C OLED display (Wi-Fi link status, IP address, live UTC clock, last NTP sync timestamp, and a blinking satellite pulse icon).
• Dependencies: Install micropython-ssd1306 on the Pico W via Thonny (Tools -> Manage packages...) or mpremote mip install ssd1306.
• Wiring:
	• Clock Interface: GP0 → GPS IN, GND → GND, VSYS → 5V Buck Converter
	• 0.91" I2C OLED:
		• VCC → 3V3(OUT) (Pin 36)
		• GND → GND (Pin 3)
		• SDA → GP8 (Pin 11)
		• SCK → GP9 (Pin 12)

3. rpi3/ — Raspberry Pi 3 (Headless systemd Daemon)

Uses pigpio DMA hardware waveforms to generate jitter-free 9600-baud inverted serial on any general-purpose GPIO pin.
• Wiring:
	• GPIO 16 (Physical Pin 36) → Clock GPS IN
	• GND (Physical Pin 34) → Clock GND
• Setup:
	1. Ensure pigpiod is installed and running (sudo systemctl enable --now pigpiod). (Note: On Raspberry Pi OS Trixie, pigpio must be compiled from source).
	2. Copy rpi3/main.py to your Pi and configure a systemd service to run /usr/bin/python3 -u /path/to/rpi3/main.py after network-online.target, time-sync.target, and pigpiod.service.

🧩 Optional: Hardware Satellite GPS Fallback Cartridge

If swapping between NTP emulation and a physical u-blox GPS module (NEO-6M / NEO-8M) on the same inverted GPS IN socket, add a single NPN transistor inverter (2N3904 / 2N2222 with a 10kΩ base resistor and 4.7kΩ collector pull-up to 5V) to invert the GPS module's standard TTL TX output.
If you'd like, I can also generate:
A matching nixie-gps.service template file to include inside the rpi3/ folderA GitHub repo description and topic tags to help other Nixie clock builders find the project
