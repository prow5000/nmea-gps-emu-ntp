import network
import ntptime
import time
from machine import Pin, UART, I2C
import rp2
import ssd1306

# =====================================================================
# 1. USER CONFIGURATION
# =====================================================================
try:
    from secrets import WIFI_SSID, WIFI_PASSWORD, NTP_SERVER
except ImportError:
    raise RuntimeError("Missing secrets.py! Copy secrets.example.py to secrets.py and upload it to the Pico.")

INVERT_SERIAL = True
GPS_BAUD      = 9600
GPS_TX_PIN    = 0  # GP0 (Physical Pin 1)

# 0.91" OLED I2C Pins (128x32)
OLED_SDA_PIN  = 8  # GP8 (Physical Pin 11)
OLED_SCL_PIN  = 9  # GP9 (Physical Pin 12)
# =====================================================================

led = Pin("LED", Pin.OUT)

# Initialize 128x32 OLED
i2c = I2C(0, sda=Pin(OLED_SDA_PIN), scl=Pin(OLED_SCL_PIN), freq=400000)
oled = ssd1306.SSD1306_I2C(128, 32, i2c)

# Custom 8x8 Satellite/Antenna Bitmap Icon
SAT_ICON = [
    0b00011000,
    0b00100100,
    0b01011010,
    0b00011000,
    0b00111100,
    0b01111110,
    0b00011000,
    0b00111100,
]

def draw_icon(x, y, bitmap, visible=True):
    for row_idx, byte in enumerate(bitmap):
        for col_idx in range(8):
            pixel = 1 if (visible and (byte & (1 << (7 - col_idx)))) else 0
            oled.pixel(x + col_idx, y + row_idx, pixel)

def show_boot_status(line1, line2="", line3=""):
    oled.fill(0)
    oled.text(line1, 0, 0, 1)
    oled.text(line2, 0, 12, 1)
    oled.text(line3, 0, 24, 1)
    oled.show()

# PIO state machine for hardware-timed Inverted UART TX
@rp2.asm_pio(sideset_init=rp2.PIO.OUT_LOW, out_init=rp2.PIO.OUT_LOW, out_shiftdir=rp2.PIO.SHIFT_RIGHT)
def inverted_uart_tx():
    pull()             .side(0) [7]
    set(x, 7)          .side(1) [7]
    label("bitloop")
    out(pins, 1)
    jmp(x_dec, "bitloop")       [6]
    nop()              .side(0) [7]

class GPSSerial:
    def __init__(self, pin_num, baud, invert):
        self.invert = invert
        if self.invert:
            self.sm = rp2.StateMachine(
                0,
                inverted_uart_tx,
                freq=8 * baud,
                sideset_base=Pin(pin_num),
                out_base=Pin(pin_num)
            )
            self.sm.active(1)
        else:
            self.uart = UART(0, baudrate=baud, tx=Pin(pin_num))

    def write(self, text):
        data = text.encode('ascii')
        if self.invert:
            for b in data:
                self.sm.put(~b & 0xFF)
        else:
            self.uart.write(data)

def nmea_checksum(sentence):
    cs = 0
    for c in sentence:
        cs ^= ord(c)
    return f"{cs:02X}"

def connect_wifi():
    wlan = network.WLAN(network.STA_IF)
    wlan.active(True)
    time.sleep(1.0)  # Let CYW43439 Wi-Fi radio finish initializing on cold boot

    while not wlan.isconnected():
        show_boot_status("NIXIE NTP SYNC", "Wi-Fi Linking...", WIFI_SSID[:16])
        wlan.disconnect()
        time.sleep(0.2)
        wlan.connect(WIFI_SSID, WIFI_PASSWORD)

        # Wait up to 10 seconds per attempt before resetting the connection
        for attempt in range(30):
            if wlan.isconnected():
                break
            led.toggle()
            dots = "." * ((attempt % 3) + 1)
            show_boot_status("NIXIE NTP SYNC", "Wi-Fi Linking" + dots, WIFI_SSID[:16])
            time.sleep(0.33)

    led.on()
    ip = wlan.ifconfig()[0]
    show_boot_status("WI-FI LINKED", f"IP:{ip}", "Syncing NTP...")
    return ip

def sync_ntp():
    ntptime.host = NTP_SERVER
    while True:
        try:
            ntptime.settime()
            return
        except Exception:
            show_boot_status("NTP RETRYING...", NTP_SERVER[:16], "Check Network")
            time.sleep(2)

# --- Startup Sequence ---
serial_out = GPSSerial(GPS_TX_PIN, GPS_BAUD, INVERT_SERIAL)
ip_addr = connect_wifi()
sync_ntp()

last_sec = -1
last_ntp_sync = time.time()
last_sync_str = "SYNC:JUST NOW"
pulse_state = False

while True:
    now = time.time()

    # Periodic 6-hour NTP re-sync with graceful fallback
    if now - last_ntp_sync > 21600:
        try:
            if not network.WLAN(network.STA_IF).isconnected():
                ip_addr = connect_wifi()
            ntptime.settime()
            last_ntp_sync = time.time()
            u = time.gmtime(last_ntp_sync)
            last_sync_str = f"SYNC {u[3]:02d}:{u[4]:02d}Z"
        except Exception:
            last_ntp_sync = now - 21600 + 300
            last_sync_str = "SYNC RETRY 5M"

    utc = time.gmtime(now)
    sec = utc[5]

    if sec != last_sec:
        last_sec = sec
        t_str = f"{utc[3]:02d}{utc[4]:02d}{sec:02d}.00"
        d_str = f"{utc[2]:02d}{utc[1]:02d}{utc[0] % 100:02d}"

        body = f"GPRMC,{t_str},A,4010.0000,N,08015.0000,W,0.0,0.0,{d_str},0.0,W"
        sentence = f"${body}*{nmea_checksum(body)}\r\n"

        serial_out.write(sentence)
        led.toggle()
        pulse_state = not pulse_state

        # Update 128x32 OLED Display
        oled.fill(0)
        # Top Row: Live UTC Time + Blinking Satellite Icon
        oled.text(f"UTC {utc[3]:02d}:{utc[4]:02d}:{sec:02d}", 0, 0, 1)
        draw_icon(118, 0, SAT_ICON, visible=pulse_state)

        # Middle Row: Mode & Baud Rate
        mode_tag = "INV" if INVERT_SERIAL else "STD"
        oled.text(f"GPS:{mode_tag} {GPS_BAUD}", 0, 12, 1)

        # Bottom Row: IP or Last Sync Status
        oled.text(last_sync_str, 0, 24, 1)
        oled.show()

    time.sleep_ms(20)
