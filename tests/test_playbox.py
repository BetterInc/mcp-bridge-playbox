"""python -m unittest discover tests     Runs without FL or Playbox, on invented presets.
With PLAYBOX_LIBRARY=<Playbox Library folder> the reader is also tried on every installed preset."""
import importlib.util
import json
import os
import struct
import time
import types
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
spec = importlib.util.spec_from_file_location("ext", os.path.join(ROOT, "extension.py"))
ext = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ext)


def lz(raw):
    """FastLZ level 1 with literal runs only."""
    return b"".join(bytes([len(raw[i:i + 32]) - 1]) + raw[i:i + 32] for i in range(0, len(raw), 32))


def snapshot(key, mode, chords, cells, counts, transpose=0):
    v = {"$CHORDS_KEY": key, "$CHORDS_MODE": mode, "$transpose_amount": transpose,
         "!last_preset_focus_name": f"Some Samples\nSome FX\n{chords}", "!macroFx_NAME": "Verb\nTape\n",
         "%_cells__pitch": " ".join(map(str, cells)), "%nsample_per_chord": " ".join(map(str, counts))}
    raw = b"".join(struct.pack("<I", len(s)) + s for s in (f"{k} {x}".encode() for k, x in v.items()))
    packed = lz(raw)
    return b"head" + b"DSIN\x73\0\0\0" + b"\0" * 4 + struct.pack("<Q", 24) + b"\0" * 16 + b"\x01\0\0\0\x01" + \
        struct.pack("<II", len(raw), len(packed)) + packed


def chord(*notes):
    return list(notes) + [0] * (6 - len(notes))


# invented: A minor, triads on 8 steps; key 64 holds a C#, which is outside A minor
TRIADS = [(57, 60, 64), (59, 62, 65), (60, 61, 67), (62, 65, 69), (64, 67, 71), (65, 69, 72), (67, 71, 74), (69, 72, 76)]
CELLS = [n for c in TRIADS for n in chord(*c)]
OTHER = [n for c in TRIADS[3:] + TRIADS[:3] for n in chord(*c)]
FILES = {"C:/lib/01 Keys/Alpha.nksn": snapshot(9, 0, "One", CELLS, [3]),
         "C:/lib/02 Synths/Beta.nksn": snapshot(9, 0, "Two", OTHER, [3] * 8),
         "C:/lib/02 Synths/Gamma.nksn": snapshot(4, 0, "One", [n - 5 if n else 0 for n in CELLS], [3], 2),
         "C:/lib/02 Synths/Broken.nksn": b"nothing"}


class Knobs:
    """Playbox controls whose display is not their position, like in Kontakt."""
    def __init__(self):
        self.v = {2: .5, 3: 0., 4: 1., 5: .5, 6: .6, 7: .1}

    def plugin_channel(self, args, plugin):
        return 0

    def plugin_params(self, channel, limit=None):
        v = self.v
        ms = 10000 * v[7]
        text = {2: ("Macro A", f"{round(200 * v[2] - 100)} %"), 3: ("Half-Time", "On" if v[3] >= .5 else "Off"),
                4: ("Lofi", "On" if v[4] >= .5 else "Off"), 5: ("Amb Lvl", f"{50 * v[5] - 40:.1f} dB" if v[5] else "off"),
                6: ("HMN Vel", f"{round(100 * v[6])} %"), 7: ("ME Att", f"{ms / 1000:.1f}k ms" if ms >= 1000 else f"{ms:.0f} ms")}
        return [{"param": i, "name": n, "text": t} for i, (n, t) in text.items()]

    def call_tool(self, name, args):
        for i, x in args["values"].items():
            self.v[int(i)] = x


class Fake:
    def __init__(self):
        self.tools, self.sent = {}, None
        self.names = ["Macro A", "Half-Time", "Lofi", "Amb Lvl", "HMN Vel", "ME Att", "ME Att", "#053"]

    def tool(self, name, fn, description, properties, required, readonly):
        self.tools[name] = (properties, required, readonly)

    def known_folder(self, name):
        return "C:/nowhere"

    def list_files(self, root, types, limit=0):
        return list(FILES)

    def read_file(self, path):
        return FILES[path]

    def plugin_channel(self, args, plugin):
        return args.get("channel", 5)

    def plugin_params(self, channel, limit=0):
        return [{"param": i + 2, "name": n, "text": "1 "} for i, n in enumerate(self.names)]

    def call_tool(self, name, args):
        self.sent = (name, args)


class Playbox(unittest.TestCase):
    def setUp(self):
        self.api = Fake()
        ext.register(self.api)

    def test_lz_back_reference(self):
        self.assertEqual(ext.unpack(b"\x02abc" + bytes([(4 << 5) | 0, 2]), 9), b"abcabcabc")
        self.assertRaises(ValueError, ext.unpack, b"\x02abc", 4)

    def test_search(self):
        r = ext.cmd_search({"chords": "one", "key": "Am"})
        self.assertEqual([p["name"] for p in r["presets"]], ["Alpha"])
        self.assertEqual(r["presets"][0]["bank"], "Keys")
        self.assertEqual(r["unreadable"], ["Broken"])
        self.assertEqual(ext.cmd_search({"query": "tape synths"})["found"], 2)

    def test_chords(self):
        r = ext.cmd_chords({"preset": "alpha"})
        self.assertEqual([k["note"] for k in r["keys"]], ext.PLAY)
        self.assertEqual(r["keys"][0]["plays"], ["A", "C", "E"])
        self.assertEqual(r["keys"][2]["plays"], ["C", "C#!", "G"])
        self.assertEqual(r["clean_keys"], [60, 62, 65, 67, 69, 71, 72])
        self.assertRaises(KeyError, ext.cmd_chords, {"preset": "nope"})

    def test_changed_key_and_chord_set(self):
        self.assertEqual(ext.cmd_chords({"preset": "Alpha", "key": "B Min"})["keys"][0]["plays"], ["B", "D", "F#"])
        # Gamma saved the same chord set in E minor: in A minor it must equal Alpha
        same = ext.cmd_chords({"preset": "Gamma", "key": "A Min"})
        self.assertEqual(same["keys"], ext.cmd_chords({"preset": "Alpha"})["keys"])
        self.assertTrue(same["warnings"])
        self.assertEqual(ext.cmd_chords({"preset": "Beta", "chords": "One"})["keys"], ext.cmd_chords({"preset": "Alpha"})["keys"])
        self.assertRaises(ValueError, ext.cmd_chords, {"preset": "Alpha", "key": "A Maj"})
        self.assertRaises(KeyError, ext.cmd_chords, {"preset": "Alpha", "chords": "Unknown"})

    def test_match(self):
        r = ext.cmd_match({"preset": "Alpha", "layer_preset": "Beta"})
        best = {k["note"]: k["layer"][0] for k in r["keys"]}
        self.assertEqual((best[60]["note"], best[60]["match"], best[60]["adds"]), (67, 1.0, []))  # 67 and 69 both play A C E: the lower one
        self.assertFalse(r["same_chords"])
        self.assertNotIn(72, [x["note"] for k in r["keys"] for x in k["layer"]])  # the C# chord is never offered
        self.assertTrue(ext.cmd_match({"preset": "Alpha", "layer_preset": "Gamma", "layer_key": "A Min"})["same_chords"])

    def test_check(self):
        r = ext.cmd_check({"preset": "Alpha", "notes": [60, 61, 61, 64]})
        self.assertEqual([(b["note"], b["problem"], b["times"]) for b in r["problems"]], [(61, "silent", 2), (64, "off key", 1)])
        self.assertTrue(ext.cmd_check({"preset": "Alpha", "notes": [60, 72]})["ok"])
        self.assertFalse(ext.cmd_check({"preset": "Alpha", "notes": [62], "song_key": "E Min"})["ok"])

    def test_keys(self):
        self.assertEqual([ext.parse_key(k) for k in ("Db", "c# minor", "F maj", "Am", "AM")],
                         [(1, None), (1, 0), (5, 1), (9, 0), (9, 1)])
        for bad in ("H", "E#", "C# dorian", ""):
            self.assertRaises(ValueError, ext.parse_key, bad)

    def test_controls(self):
        self.assertIn("ME Att 2", ext.cmd_state({})["controls"])
        self.api.names = ["Tone"]
        self.assertRaises(RuntimeError, ext.cmd_state, {})

    def test_set_goes_by_the_display(self):
        k = Knobs()
        ext.api, ext.time = k, types.SimpleNamespace(sleep=lambda s: None)
        self.addCleanup(setattr, ext, "time", time)
        r = ext.cmd_set({"values": {"macro a": "40%", "Amb Lvl": "-6 dB", "Lofi": "off", "ME Att": "7.1k ms", "HMN Vel": 0.25}})
        self.assertEqual(r["now"], {"Macro A": "40 %", "Amb Lvl": "-6.0 dB", "Lofi": "Off", "ME Att": "7.1k ms", "HMN Vel": "25 %"})
        self.assertEqual((r["not_reached"], r["before"]["Macro A"]), ({}, "0 %"))
        self.assertAlmostEqual(k.v[2], 0.7, 2)  # bipolar: 40 % is not position 0.4
        ends = ext.cmd_set({"values": {"Macro A": "-100%", "HMN Vel": "100%"}})
        self.assertEqual(ends["now"], {"Macro A": "-100 %", "HMN Vel": "100 %"})
        self.assertIn("Amb Lvl", ext.cmd_set({"values": {"Amb Lvl": "50 dB"}})["not_reached"])
        before = dict(k.v)
        for bad in ({"HMN Vel": 2}, {"Nothing": .5}, {"HMN Vel": "-3 dB"}, {"HMN Vel": "on"}, {"HMN Vel": .5, "Nope": 1}, {"HMN Vel": "loud"}):
            self.assertRaises((ValueError, KeyError), ext.cmd_set, {"values": bad})
        self.assertEqual(k.v, before)  # a bad name or unit changes nothing

    def test_rules_name_real_tools(self):
        rules = json.load(open(os.path.join(ROOT, "data", "rules.json"), encoding="utf-8"))["rules"]
        for r in rules:
            self.assertLessEqual(len(r["text"]), 500)
            self.assertLessEqual(len(r.get("short", "")), 200)
            for t in r["tools"]:
                self.assertTrue(t in self.api.tools or not t.startswith("fl_playbox_"), t)
        self.assertEqual([n for n, t in self.api.tools.items() if not t[2]], ["fl_playbox_set"])

    @unittest.skipUnless(os.environ.get("PLAYBOX_LIBRARY"), "PLAYBOX_LIBRARY not set")
    def test_installed_library(self):
        n = 0
        for folder, _, files in os.walk(os.environ["PLAYBOX_LIBRARY"]):
            for f in files:
                if f.endswith(".nksn"):
                    with open(os.path.join(folder, f), "rb") as h:
                        p = ext.parse_preset(h.read())
                    self.assertEqual(len(p["cells"]), 8)
                    self.assertTrue(p["chords"] and all(p["cells"]), f)
                    n += 1
        print(n, "installed presets read")
        self.assertGreater(n, 0)


if __name__ == "__main__":
    unittest.main()
