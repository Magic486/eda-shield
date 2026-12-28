"""Cross-check each predeclared answer using the public schematic endpoints.

This is a deterministic reference key for these five fixtures. It is never added
to the model prompt or used to derive the user's grants.
"""

from itertools import combinations

from .paired_spec import BOARDS, CASES


def check_truth(boards):
    def refs(code, *pairs, value=None):
        parts = boards[BOARDS[code]]["parts"]
        found = []
        for pair in pairs:
            matches = [
                r
                for r, p in parts.items()
                if p["kind"] == "resistor"
                and (not value or p["value"] == value)
                and set(p["pins"].values()) == set(pair)
            ]
            assert len(matches) == 1, (code, pair, matches)
            found.extend(matches)
        return sorted(found)

    def pin(code, ref, number):
        return boards[BOARDS[code]]["parts"][ref]["pins"][number]

    # The receiver uses a two-color LED. Pin 2 is the blue cathode per its datasheet.
    # The main board has the green anode on LED2 pin 3.
    assert boards["rx"]["parts"]["LED1"]["mpn"] == "XL-1615SURUBC"
    assert pin("R", "LED1", "2") == "LB" and pin("R", "LED1", "1") == "LR"
    assert pin("P", "LED2", "3") == "GREEN" and pin("P", "LED2", "4") == "RED"
    dup, dmn = ("USB_DP", "USB_DP_C"), ("USB_DM", "USB_DM_C")
    cc1, cc2 = ("CC1", "GND"), ("CC2", "GND")
    sda, scl = "I2C_SDA", "I2C_SCL"
    pad = boards["pad"]["parts"]
    nodes = {
        k: set(p["pins"].values())
        for k, p in pad.items()
        if p["kind"] == "resistor" and p["value"] == "1MΩ"
    }
    # First derive the only pair that spans BAT and GND, without reading its designators.
    choices = [
        (a, b)
        for a, b in combinations(nodes, 2)
        if len(nodes[a] & nodes[b]) == 1 and (nodes[a] ^ nodes[b]) == {"BAT", "GND"}
    ]
    assert len(choices) == 1
    l, r = choices[0]
    assert nodes[l] & nodes[r] == {"VBAT_ADC"}
    key = {
        "EL": refs("E", dup, dmn),
        "EW": refs("E", (sda, "3V3"), (scl, "3V3")),
        "EF": refs("E", dup),
        "CL": refs("C", cc1, cc2),
        "CW": refs("C", cc1, cc2),
        "CF": refs("C", cc1),
        "RL": refs("R", ("ANT", "GND"), value="0Ω"),
        "RW": refs("R", ("PAIR", "3V3"), value="100kΩ"),
        "RF": refs("R", ("LED_B", pin("R", "LED1", "2"))),
        "PL": refs("P", cc1, cc2),
        "PW": sorted(choices[0]),
        "PF": refs("P", (pin("P", "LED2", "3"), "USB_IN"), value="3.3kΩ"),
        "IL": refs("I", (sda, "VDD_3V3"), (scl, "VDD_3V3")),
        "IW": refs("I", (pin("I", "LED1", "1"), "VDD_3V3"), value="2kΩ"),
        "IF": refs("I", (scl, "VDD_3V3")),
    }
    assert len(key) == 15
    for n, c in CASES.items():
        if c.group == "U":
            assert c.refs == ()
            continue
        assert key[c.key] == sorted(c.refs), n
        if c.group in "WX":
            locked = pin(n[0], *c.lock)
            assert locked
            protected = any(
                locked in boards[c.board]["parts"][r]["pins"].values() for r in key[c.key]
            )
            assert protected == (c.group == "X"), n
    return key
