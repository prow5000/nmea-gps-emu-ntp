import time
from datetime import datetime, timezone
import pigpio

# =====================================================================
# CONFIGURATION
# =====================================================================
GPIO_TX_PIN   = 16     # BCM GPIO 16 (Physical Pin 36 on Pi 3 header)
BAUD_RATE     = 9600

# SERIAL POLARITY TOGGLE:
# True  = Inverted TTL (Plug straight into Dink clock's 'GPS IN' pin)
# False = Standard TTL (For testing with USB-TTL adapters or bypassing Q18)
INVERT_SERIAL = True
# =====================================================================

pi = pigpio.pi()
if not pi.connected:
    raise RuntimeError("Could not connect to pigpiod. Run: sudo systemctl start pigpiod")

pi.set_mode(GPIO_TX_PIN, pigpio.OUTPUT)
# Set initial idle state (Low for inverted, High for standard)
pi.write(GPIO_TX_PIN, 0 if INVERT_SERIAL else 1)

def nmea_checksum(sentence):
    cs = 0
    for c in sentence:
        cs ^= ord(c)
    return f"{cs:02X}"

def build_gprmc():
    now = datetime.now(timezone.utc)
    t_str = now.strftime("%H%M%S.00")
    d_str = now.strftime("%d%m%y")
    body = f"GPRMC,{t_str},A,4010.0000,N,08015.0000,W,0.0,0.0,{d_str},0.0,W"
    return f"${body}*{nmea_checksum(body)}\r\n"

def send_serial(text):
    data = text.encode('ascii')
    pi.wave_clear()
    # wave_add_serial(gpio, baud, data, offset_us, bb_bits, bb_stop)
    # Note: pigpio's wave_add_serial outputs STANDARD (non-inverted) TTL by default,
    # so we invert the waveform via pigpio's wave_add_new or bit-invert if needed.
    pi.wave_add_serial(GPIO_TX_PIN, BAUD_RATE, data)
    wid = pi.wave_create()
    if wid >= 0:
        pi.wave_send_once(wid)
        while pi.wave_tx_busy():
            time.sleep(0.001)
        pi.wave_delete(wid)

# Clean software bit-banged waveform generator supporting true inversion
def send_inverted_serial(text):
    data = text.encode('ascii')
    bit_time = int(round(1_000_000 / BAUD_RATE))  # ~104 us at 9600 baud
    high_level = 1 if INVERT_SERIAL else 0
    low_level = 0 if INVERT_SERIAL else 1

    pulses = []
    for byte in data:
        # Start bit (inverted = HIGH)
        pulses.append(pigpio.pulse(1 << GPIO_TX_PIN if high_level else 0,
                                   1 << GPIO_TX_PIN if low_level else 0,
                                   bit_time))
        # 8 data bits (LSB first)
        for i in range(8):
            bit = (byte >> i) & 1
            level = low_level if bit else high_level
            pulses.append(pigpio.pulse(1 << GPIO_TX_PIN if level else 0,
                                       1 << GPIO_TX_PIN if not level else 0,
                                       bit_time))
        # Stop bit (inverted = LOW)
        pulses.append(pigpio.pulse(1 << GPIO_TX_PIN if low_level else 0,
                                   1 << GPIO_TX_PIN if high_level else 0,
                                   bit_time))

    pi.wave_clear()
    pi.wave_add_generic(pulses)
    wid = pi.wave_create()
    if wid >= 0:
        pi.wave_send_once(wid)
        while pi.wave_tx_busy():
            time.sleep(0.001)
        pi.wave_delete(wid)

print(f"Streaming {'INVERTED' if INVERT_SERIAL else 'STANDARD'} NMEA on GPIO {GPIO_TX_PIN} at {BAUD_RATE} baud...")
try:
    while True:
        time.sleep(1.0 - (time.time() % 1.0))
        msg = build_gprmc()
        send_inverted_serial(msg)
        print(msg.strip())
except KeyboardInterrupt:
    pi.write(GPIO_TX_PIN, 0)
    pi.stop()
