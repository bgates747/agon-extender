#!/usr/bin/env python3
"""Draw the Agon breadboard wiring and P4-PC contacts for SPI planning."""
from pathlib import Path
import hashlib
import re
from html import escape
import xml.etree.ElementTree as ET

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
SOURCE = ROOT / "hardware/designs/light2-harness-r01/legacy-evidence/wiring-diagram.svg"
NS = {"s": "http://www.w3.org/2000/svg"}
legacy = ET.parse(SOURCE).getroot()
agon = {}
agon_jumper = {}
# These groups are the even and odd Agon banks in the preserved SVG.
for bank_id in ("g882", "g812"):
    elements = list(legacy.find(f"./s:g[@id='{bank_id}']", NS))
    for contact, label in zip(elements, elements[1:]):
        if contact.tag != f"{{{NS['s']}}}rect" or label.tag != f"{{{NS['s']}}}text":
            continue
        match = re.fullmatch(r"(\d+)\s+(.+)", "".join(label.itertext()).strip())
        if match:
            pin = int(match[1])
            # The legacy drawing's suffixes describe its transport.
            agon[pin] = match[2].partition(" / ")[0]
            agon_jumper[pin] = (contact.attrib["fill"], label.attrib["fill"])
agon.update({2: "+5 V USB", 3: "GND", 4: "+5 V", 5: "GND",
             25: "PB2 / SS (GPIO_CS)", 28: "CLKOUT", 33: "GND", 34: "+3.3 V"})
assert set(agon) == set(range(1, 35)), "all 34 Agon contacts must be labelled"
pc = {1: "+3.3 V", 2: "+5 V", 3: "GND", 4: "GPIO26 / USB1 N",
      5: "ESP_EN", 6: "GPIO27 / USB1 P", 7: "GPIO2 / User LED", 8: "GPIO14",
      9: "GPIO15", 10: "GPIO16", 11: "GPIO17", 12: "GPIO18 / MISO_ARM_N", 13: "GPIO19",
      14: "GPIO20", 15: "GPIO32", 16: "GPIO33",
      17: "GPIO36", 18: "GPIO46", 19: "GPIO47", 20: "GPIO48"}
# EXT1 contact -> Agon GPIO1 contact and signal at P4.
# In each bank the two ends follow the same physical top-to-bottom order.
wiring = {
    3: (33, "GND"),
    8: (32, "MOSI"),
    9: (31, "SCK"),
    10: (26, "P4_CS_N"),
    11: (27, "MISO"),
    13: (19, "UART CTS"),
    14: (20, "UART RTS"),
    15: (17, "UART RX"),
    16: (18, "UART TX"),
    19: (13, "READY_N"),
}
agon_uart_roles = {"UART RX": "UART TX", "UART TX": "UART RX",
                  "UART CTS": "UART RTS", "UART RTS": "UART CTS"}
for pc_pin, (agon_pin, signal) in wiring.items():
    if signal != "GND":
        agon[agon_pin] += f" / {agon_uart_roles.get(signal, signal)}"
        pc[pc_pin] += f" / {signal}"
agon_wired = {route[0] for route in wiring.values()} | {34}
spi_signals = {"SCK", "MOSI", "MISO", "P4_CS_N", "READY_N"}
pc_colours = {pin: agon_jumper[route[0]] for pin, route in wiring.items()}
pc_colours[12] = ("#e6edf6", "#20242b")  # Local U1 connection, shown in the detail panel.
bank_x = {True: 160, False: 1060}
first, pitch = 756, 29
breadboard_pulls = {17: 15000, 18: 15000, 19: 15000, 20: 15000,
                   13: 10000, 26: 10000}
parts = ['<?xml version="1.0" encoding="UTF-8"?>',
         '<svg xmlns="http://www.w3.org/2000/svg" width="1800" height="1780" viewBox="0 0 1800 1780" font-family="DejaVu Sans, sans-serif">',
         '<title>Agon Light 2 and Olimex P4-PC Rev C — breadboard wiring</title>',
         '<desc>Candidate SPI and UART wiring. Both banks route without crossings. Each breadboard-to-P4 lead continues the colour of its Agon jumper.</desc>',
         '<rect width="1800" height="1780" fill="white"/>']


def text(x, y, value, size=16, fill="#20242b", anchor="start", bold=False):
    parts.append(f'<text x="{x}" y="{y}" font-size="{size}" fill="{fill}" text-anchor="{anchor}" font-weight="{"bold" if bold else "normal"}">{escape(value)}</text>')


def rect(x, y, w, h, fill="#f5f6f8", stroke="#c2c8d0", **attrs):
    attributes = " ".join(f'{k.replace("_", "-")}="{escape(str(v))}"' for k, v in attrs.items())
    parts.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" fill="{fill}" stroke="{stroke}" {attributes}/>')


def path(d, stroke, width=3, **attrs):
    attributes = " ".join(f'{k.replace("_", "-")}="{escape(str(v))}"' for k, v in attrs.items())
    parts.append(f'<path d="{d}" fill="none" stroke="{stroke}" stroke-width="{width}" stroke-linejoin="round" {attributes}/>')


text(40, 40, "Agon Light 2 and Olimex ESP32-P4-PC Rev C", 28, bold=True)
text(40, 69, "SPI harness planning", 16, "#56606e")
text(40, 99, "Pin numbers are viewed from the board side. Wiring-side socket views are mirrored.", 17)

# Move the breadboard drawing up without changing individual wire geometry.
parts.append('<g transform="translate(0 -494)">')
path("M 40 611 H 1760", "#c2c8d0", 1)
text(40, 645, "Breadboard wiring", 21, bold=True)
text(40, 671, "Each lead from the breadboard to P4-PC continues the colour of its Agon jumper.", 16, "#56606e")


def bank(odd, x):
    title = "Odd-numbered contacts" if odd else "Even-numbered contacts"
    text(x, 712, title, 20, bold=True)
    text(x, 739, "Agon GPIO1", 16, bold=True)
    text(x + 420, 739, "P4-PC EXT1 · LAN/HDMI end", 16, bold=True)
    a_y = {pin: first + i * pitch for i, pin in enumerate(range(33 if odd else 34, 0, -2))}
    p_pins = range(1 if odd else 2, 21, 2)
    for pin, y in a_y.items():
        active = pin in agon_wired
        fill, ink = agon_jumper[pin]
        rect(x, y, 235, 24, fill, "#555555" if active else "#c2c8d0", id=f'agon-bank-pin{pin}')
        text(x + 8, y + 17, f"{pin:2d}  {agon[pin]}", 14, ink, bold=active)
    for i, pin in enumerate(p_pins):
        y = first + i * pitch
        colour, ink = pc_colours.get(pin, ("#f5f6f8", "#20242b"))
        if colour == "#808080":
            ink = "#20242b"
        rect(x + 420, y, 255, 24, colour, "#555555" if pin in pc_colours else "#c2c8d0",
             id=f'pc-bank-pin{pin}')
        text(x + 428, y + 17, f"{pin:2d}  {pc[pin]}", 13, ink, bold=pin in pc_colours)
    text(x + 420, first + len(p_pins) * pitch + 12, "USB-A end", 12, "#56606e")

    rail_x = x - 120
    for source, resistance in breadboard_pulls.items():
        if source not in a_y:
            continue
        sy = a_y[source] + 12
        # The breadboard pulls use the Agon's local 3.3 V rail.
        jumper = agon_jumper[source][0]
        path(f"M {x} {sy} H {x-20}", "#555555" if jumper == "#ffffff" else jumper, 2)
        rect(x-80, sy-8, 60, 16, "#fffaf0", "#8d6e63",
             id=f"pull-agon-{source}", data_agon_pin=source,
             data_resistance_ohm=resistance, data_rail="AGON_3V3")
        text(x-50, sy+4, f"{resistance // 1000} kΩ", 11, anchor="middle", bold=True)
        path(f"M {x-80} {sy} H {rail_x}", "#d32f2f", 2)
        rect(rail_x-2, sy-2, 4, 4, "#d32f2f", "#d32f2f")


# Shared Agon positive rail, fed only by Agon pin 34. PC power pins stay open.
path("M 1060 768 H 940 V 690 H 40 V 1058", "#d32f2f", 3, id="agon-power-feed", data_agon_pin=34)
path("M 940 768 V 1000", "#d32f2f", 3)
text(545, 686, "Agon +3.3 V — from pin 34", 14, "#b71c1c", anchor="middle", bold=True)
text(40, 815, "+3.3 V", 12, "#b71c1c")
text(940, 815, "+3.3 V", 12, "#b71c1c")
bank(True, bank_x[True])
bank(False, bank_x[False])
path("M 885 699 V 1283", "#dce0e6", 1)

for pc_pin, (agon_pin, signal) in wiring.items():
    source = bank_x[bool(agon_pin % 2)] + 235
    terminal = source + 36
    destination = bank_x[bool(pc_pin % 2)] + 420
    source_y = first + (34 - agon_pin) // 2 * pitch + 12
    dest_y = first + (pc_pin - 1) // 2 * pitch + 12
    jumper = agon_jumper[agon_pin][0]
    if jumper == "#ffffff":
        path(f"M {source} {source_y} H {terminal}", "#555555", 5)
    path(f"M {source} {source_y} H {terminal}", jumper, 3, id=f"jumper-agon-{agon_pin}")

    # Use the same horizontal departure distance in each row so the
    # isolation blocks fit and the direct runs keep their relative order.
    route = f"M {terminal} {source_y} H {terminal + 68} L {destination} {dest_y}"
    path(route, "white", 7)
    if jumper == "#ffffff":
        path(route, "#555555", 5)
    path(route, jumper, 3, id=f"lead-ext1-{pc_pin}",
         data_agon_pin=agon_pin, data_pc_pin=pc_pin, data_signal=signal)
    parts.append(f'<circle cx="{terminal}" cy="{source_y}" r="4" fill="#fff" stroke="#333" id="terminal-{agon_pin}"/>')
    if signal in spi_signals:
        label = "MISO gate" if signal == "MISO" else "ISO"
        rect(terminal + 8, source_y - 8, 57, 16, "#f5f6f8", "#555555", id=f"isolation-ext1-{pc_pin}")
        text(terminal + 36, source_y + 4, label, 10, anchor="middle", bold=True)

path("M 40 1294 H 1760", "#c2c8d0", 1)
text(40, 1328, "Agon breadboard pulls and SPI isolation", 20, bold=True)
text(40, 1358, "Pull-ups to Agon +3.3 V: 15 kΩ on the four UART lines, 10 kΩ on READY_N (PD4) and P4_CS_N (PB5).", 17)
text(40, 1386, "Move the existing 10 kΩ pull-up from PD7 to PB5. Remove the pulls on PC4–PC7 and PD5.", 16)
text(40, 1414, "ISO marks an isolation stage. The MISO gate must release the shared SD bus when P4 is deselected, reset or unpowered.", 16)
text(40, 1442, "Isolation must keep P4 CS inactive if its output floats. Keep the GPIO20 and GPIO32 sensing links open and the rails separate.", 16)
text(40, 1470, "READY_N on GPIO47 needs P4 LDO4 at 3.3 V. This layout moves P4 UART RX and TX; use a matching firmware pin map.", 16)
text(40, 1497, "Pin references: Olimex AgonLight2 Rev B GPIO1 and ESP32-P4-PC Rev C EXT1", 13, "#56606e")
parts.append("</g>")

# The inline marker in the harness refers to this component-side detail.
path("M 40 1042 H 1760", "#c2c8d0", 1)
text(40, 1077, "MISO gate", 21, bold=True)
def header_contact(x, y, pin, label, colours, net, connector, wire_end):
    colour, ink = colours
    width = 315
    rect(x, y - 13, width, 26, colour, "#555555",
         id=f"miso-{connector}-pin{pin}", data_net=net)
    board = "Agon" if connector == "agon" else "P4"
    text(x + 8, y + 5, f"{board}  {pin:2d}  {label}", 14, ink, bold=True)
    edge = x + width if wire_end > x else x
    path(f"M {edge} {y} H {wire_end}", "#555555" if colour == "#ffffff" else colour, 2)
    text((edge + wire_end) // 2, y - 8, net, 13, anchor="middle", bold=True)


text(1000, 1140, "U1 · SN74LV125AN · DIP-14 top view", 17, anchor="middle", bold=True)
rect(920, 1152, 160, 364, "#262a31", "#16191d", rx=9, id="miso-u1-body")
path("M 985 1152 A 15 15 0 0 0 1015 1152", "#f5f6f8", 2)
parts.append('<circle cx="928" cy="1162" r="3" fill="#f5f6f8"/>')
left_pins = [(1, "1/OE", "MISO_OE_N"), (2, "1A", "P4_MISO"), (3, "1Y", "AGON_SD_MISO"),
             (4, "2/OE", "MISO_ARM_N"), (5, "2A", "P4_CS_IN_N"), (6, "2Y", "MISO_OE_N"),
             (7, "GND", "GND")]
right_pins = [(14, "VCC", "P4_3V3"), (13, "4/OE", "P4_3V3"), (12, "4A", "GND"),
              (11, "4Y", "NC"), (10, "3/OE", "P4_3V3"), (9, "3A", "GND"), (8, "3Y", "NC")]
header_contacts = {
    2: (11, pc[11], pc_colours[11], "ext1"),
    3: (27, agon[27], agon_jumper[27], "agon"),
    4: (12, pc[12], pc_colours[12], "ext1"),
    5: (10, pc[10], pc_colours[10], "ext1"),
    14: (1, pc[1], ("#f5f6f8", "#20242b"), "ext1"),
}
for left, pins in ((True, left_pins), (False, right_pins)):
    for row, (pin, function, net) in enumerate(pins):
        y = 1170 + row * 54
        x = 833 if left else 1080
        rect(x, y - 11, 87, 22, "#f5f6f8", "#555555", id=f"miso-u1-pin{pin}", data_net=net)
        text(x + 8, y + 5, f"{pin:2d}  {function}", 14, bold=True)
        start, end = (833, 791) if left else (1167, 1209)
        if pin in (1, 6):
            continue
        if pin in header_contacts:
            header_pin, label, colours, connector = header_contacts[pin]
            header_contact(350 if left else 1350, y, header_pin, label,
                           colours, net, connector, start)
            continue
        if pin == 7:
            for offset, header_pin, label, colours, connector in (
                (-17, 33, agon[33], agon_jumper[33], "agon"),
                (17, 3, pc[3], pc_colours[3], "ext1"),
            ):
                header_contact(350, y + offset, header_pin, label, colours, net, connector, 740)
            path(f"M {start} {y} H 740 M 740 {y-17} V {y+17}", "#555555", 2)
            parts.append(f'<circle cx="740" cy="{y}" r="3" fill="#555555"/>')
            continue
        if net == "NC":
            end = start - 15 if left else start + 15
            path(f"M {end-4} {y-4} L {end+4} {y+4} M {end-4} {y+4} L {end+4} {y-4}",
                 "#555555", 1.5)
        path(f"M {start} {y} H {end}", "#555555", 2)
        text(end - 8 if left else end + 8, y + 5, net, 14,
             anchor="end" if left else "start", bold=True)

# Channel 2 drives channel 1's enable. Route the feedback around the
# contact labels, and use the same net name at its R2 pull-up.
path("M 833 1440 H 290 V 1170 H 833 M 290 1305 H 100", "#555555", 2,
     id="miso-oe-feedback", data_net="MISO_OE_N")
parts.append('<circle cx="290" cy="1305" r="4" fill="#555555"/>')
text(100, 1294, "MISO_OE_N", 14, bold=True)
text(100, 1327, "R2 pull-up →", 14)

parts.append('<g transform="translate(-1385 433)">')
text(1450, 1140, "U1 supply bypass", 16, bold=True)
text(1450, 1175, "P4_3V3", 14, bold=True)
path("M 1485 1182 V 1204 M 1464 1204 H 1506 M 1464 1214 H 1506 M 1485 1214 V 1237", "#555555", 2)
text(1515, 1214, "C1 · 100 nF", 14)
text(1450, 1256, "GND", 14, bold=True)
text(1450, 1281, "Place C1 close to pins 14 and 7.", 14)

parts.append("</g>")
for number, net in enumerate(("MISO_ARM_N", "MISO_OE_N", "P4_CS_IN_N"), start=1):
    y = 1575 + (number - 1) * 34
    text(1360, y + 5, net, 14, anchor="end", bold=True)
    path(f"M 1368 {y} H 1394 M 1514 {y} H 1540", "#555555", 2)
    rect(1394, y - 11, 120, 22, "#fffaf0", "#8d6e63",
         id=f"miso-pullup-r{number}", data_net=net, data_rail="P4_3V3", data_resistance_ohm=10000)
    text(1454, y + 5, f"R{number} · 10 kΩ", 13, anchor="middle", bold=True)
    text(1548, y + 5, "P4_3V3", 14, bold=True)

text(65, 1736, "GPIO18 releases MISO_ARM_N during reset. Pull it low only after configuring and arming SPI.", 16, bold=True)
text(65, 1761, "U1 channel 2 then passes P4_CS_IN_N (after the CS isolator) to MISO_OE_N. U1 is off when P4_3V3 is off.", 16)
parts.append("</svg>")
target = HERE / "wiring-diagram.svg"
target.write_text("\n".join(parts) + "\n")
print(f"Wrote {target.relative_to(ROOT)}")
print("Legacy source SHA256:", hashlib.sha256(SOURCE.read_bytes()).hexdigest())
