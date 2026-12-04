import network
import ntptime
import time
from machine import Pin, UART
import rp2

# =====================================================================
# 1. USER CONFIGURATION
# =====================================================================
try:
    from secrets import WIFI_SSID, WIFI_PASSWORD, NTP_SERVER
except ImportError:
    raise RuntimeError("Missing secrets.py! Copy secrets.example.py to secrets.py and upload it to the Pico.")

# SERIAL POLARITY TOGGLE:
# True  = Inverted TTL (Plug directly into Dink clock's 'GPS IN' pin)
# False = Standard TTL (For testing with USB-TTL adapters or bypassing Q18)
INVERT_SERIAL = True

GPS_BAUD      = 9600
GPS_TX_PIN    = 0  # GP0 (Physical Pin 1 on the Pico W)
# =====================================================================

led = Pin("LED", Pin.OUT)

# PIO state machine for hardware-timed Inverted UART TX (Idle Low, Start High)
@rp2.asm_pio(sideset_init=rp2.PIO.OUT_LOW, out_init=rp2.PIO.OUT_LOW, out_shiftdir=rp2.PIO.SHIFT_RIGHT)
def inverted_uart_tx():
    pull()             .side(0) [7]  # Idle low; wait for byte in FIFO
    set(x, 7)          .side(1) [7]  # Start bit (inverted = HIGH)
    label("bitloop")
    out(pins, 1)                     # Shift 1 bit out (already inverted in Python)
    jmp(x_dec, "bitloop")       [6]  # Loop 8 data bits
    nop()              .side(0) [7]  # Stop bit (inverted = LOW)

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
                # Invert byte (~b & 0xFF) so PIO shifts out inverted logic levels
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
            print("NTP time synced from", NTP_SERVER)
            return
        except Exception as e:
            print("NTP sync failed, retrying...", e)
            time.sleep(2)

# --- Main Execution ---
serial_out = GPSSerial(GPS_TX_PIN, GPS_BAUD, INVERT_SERIAL)
connect_wifi()
sync_ntp()

last_sec = -1
last_ntp_sync = time.time()

while True:
    now = time.time()

    # Re-sync with NTP every 6 hours without crashing if Wi-Fi drops briefly
    if now - last_ntp_sync > 21600:
        try:
            if not network.WLAN(network.STA_IF).isconnected():
                connect_wifi()
            ntptime.settime()
            last_ntp_sync = time.time()
        except Exception:
            # Retry in 5 minutes instead of crashing
            last_ntp_sync = now - 21600 + 300

    utc = time.gmtime(now)
    sec = utc[5]

    if sec != last_sec:
        last_sec = sec
        t_str = f"{utc[3]:02d}{utc[4]:02d}{sec:02d}.00"
        d_str = f"{utc[2]:02d}{utc[1]:02d}{utc[0] % 100:02d}"

        body = f"GPRMC,{t_str},A,4010.0000,N,08015.0000,W,0.0,0.0,{d_str},0.0,W"
        sentence = f"${body}*{nmea_checksum(body)}\r\n"

        serial_out.write(sentence)
        led.toggle()  # Blink onboard LED once per second as data transmits

    time.sleep_ms(20)

