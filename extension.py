"""MCP Bridge Playbox: Native Instruments Playbox inside Kontakt 8.

Playbox plays chords, not notes: only the 8 white keys C5-C6 (MIDI 60-72, FL octave names) sound, and what each
one plays depends on the preset, its chord set and its key. This extension reads that from the preset files (.nksn)
of the user's own installed library. It never changes a library file and ships no library data."""
import os
import re
import time
import struct

PLUGIN = "Kontakt 8"
KEYS = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]
FLATS = {"DB": 1, "EB": 3, "GB": 6, "AB": 8, "BB": 10}
PLAY = [60, 62, 64, 65, 67, 69, 71, 72]
SCALES = {0: [0, 2, 3, 5, 7, 8, 10], 1: [0, 2, 4, 5, 7, 9, 11]}
MODES = {0: "Min", 1: "Maj"}

api = None
_cache = {"root": None, "files": None, "presets": {}}


# --- preset files ----------------------------------------------------------------------------------

def unpack(src, size):
    """FastLZ (level 1/2) decompression."""
    out, level, c, i = bytearray(), (src[0] >> 5) + 1, src[0] & 31, 1
    while True:
        if c >= 32:
            ln, ofs = (c >> 5) - 1, (c & 31) << 8
            if ln == 6:
                while True:
                    b = src[i]
                    i += 1
                    ln += b
                    if level == 1 or b != 255:
                        break
            b = src[i]
            i += 1
            ofs += b
            if level == 2 and b == 255 and c & 31 == 31:
                ofs = (src[i] << 8) + src[i + 1] + 8191
                i += 2
            p, n = len(out) - ofs - 1, ln + 3
            if p < 0:
                raise ValueError("bad back reference")
            while n > 0:  # overlapping copies repeat
                part = out[p:p + n]
                out += part
                n -= len(part)
        else:
            out += src[i:i + c + 1]
            i += c + 1
        if i >= len(src):
            break
        c = src[i]
        i += 1
    if len(out) != size:
        raise ValueError(f"unpacked {len(out)} of {size} bytes")
    return bytes(out)


def settings(data):
    """The unpacked script settings of a Playbox snapshot."""
    o = data.find(b"DSIN\x73\0\0\0")
    if o < 0:
        raise ValueError("no settings block")
    base = o + 12 + struct.unpack_from("<Q", data, o + 12)[0]
    if data[base:base + 5] != b"\x01\0\0\0\x01":
        raise ValueError("no compressed settings block")
    size, packed = struct.unpack_from("<II", data, base + 5)
    return unpack(data[base + 13:base + 13 + packed], size)


def variable(d, name):
    """A saved script variable: u32 length + '<name> <value>'."""
    i = d.find(name.encode() + b" ")
    if i < 4:
        return None
    n = struct.unpack_from("<I", d, i - 4)[0]
    return d[i + len(name) + 1:i + n].decode("latin-1")


def _pad(values, n):
    """Kontakt drops repeated values at the end of a saved array."""
    return (values + [values[-1]] * n)[:n]


def parse_preset(data):
    d = settings(data)
    names = (variable(d, "!last_preset_focus_name") or "").split("\n") + ["", "", ""]
    pitch = _pad([int(v) for v in variable(d, "%_cells__pitch").split()], 48)
    count = _pad([int(v) for v in variable(d, "%nsample_per_chord").split()], 8)
    return {"key": int(variable(d, "$CHORDS_KEY")), "mode": int(variable(d, "$CHORDS_MODE")),
            "transpose": int(variable(d, "$transpose_amount") or 0),
            "samples": names[0], "fx": names[1], "chords": names[2],
            "macros": [m.strip() for m in (variable(d, "!macroFx_NAME") or "").split("\n") if m.strip()],
            "cells": [pitch[i * 6:i * 6 + 6][:count[i]] for i in range(8)]}


def _roots(args):
    if args.get("library"):
        return [str(args["library"])]
    public = os.environ.get("PUBLIC") or "C:\\Users\\Public"
    roots = [os.path.join(public, "Documents", "Playbox Library")]
    docs = api.known_folder("documents")
    if docs:
        roots.append(os.path.join(docs, "Playbox Library"))
    return roots


def _files(args):
    """{preset name: path}; the folder is remembered once it was found or given."""
    if args.get("library") or _cache["files"] is None:
        for root in _roots(args):
            found = api.list_files(root, ".nksn", 10000) or []
            if found:
                _cache.update(root=root, presets={},
                              files={re.split(r"[\\/]", str(p))[-1][:-5]: str(p) for p in found})
                break
        else:
            raise RuntimeError(f"no Playbox presets in {_roots(args)}; pass library=<Playbox Library folder> "
                               "(Native Access shows where it is installed)")
    return _cache["files"]


def _preset(name, args):
    files = _files(args)
    want = " ".join(str(name).lower().split())
    hit = next((n for n in files if n.lower() == want), None)
    if hit is None:
        near = [n for n in files if want in n.lower()][:8]
        raise KeyError(f"no Playbox preset {name!r}" + (f"; did you mean {near}?" if near else ""))
    if hit not in _cache["presets"]:
        data = api.read_file(files[hit])
        if not data:
            raise RuntimeError(f"cannot read {files[hit]}")
        _cache["presets"][hit] = dict(parse_preset(data), name=hit,
                                      bank=re.sub(r"^\d+ ", "", re.split(r"[\\/]", files[hit])[-2]))
    return _cache["presets"][hit]


def _all(args):
    rows, bad = [], []
    for n in sorted(_files(args)):
        try:
            rows.append(_preset(n, args))
        except (ValueError, struct.error, IndexError, AttributeError, TypeError, RuntimeError):
            bad.append(n)
    return rows, bad


# --- keys and chords -------------------------------------------------------------------------------

def parse_key(text):
    """'C# Min' / 'Db' / 'e minor' -> (pitch class, mode or None)."""
    m = re.fullmatch(r"\s*([A-Ga-g])([#b]?)\s*(min|minor|m|maj|major)?\s*", str(text), re.I)
    note = (m.group(1) + m.group(2)).upper() if m else ""
    pc = FLATS.get(note, KEYS.index(note) if note in KEYS else None)
    if pc is None:
        raise ValueError(f"key {text!r} not understood; use e.g. 'C# Min'")
    word = m.group(3) or ""
    return pc, None if not word else int(word == "M" or word.lower().startswith("maj"))


def key_name(pc, mode):
    return f"{KEYS[pc]} {MODES.get(mode, '?')}"


def scale_of(pc, mode):
    return {(pc + s) % 12 for s in SCALES.get(mode, SCALES[0])}


def table(p, key=None, chords_from=None):
    """[(MIDI key, [pitch classes])] of a preset, in the key and with the chord set now chosen in Playbox."""
    src = chords_from or p
    move = (p["key"] if key is None else key) - src["key"]
    return [(k, list(dict.fromkeys((n + move) % 12 for n in c))) for k, c in zip(PLAY, src["cells"])]


def _setup(args, prefix=""):
    """The preset named in args with the user's changes to key and chord set: (preset, key, mode, table)."""
    p = _preset(args[prefix + "preset"], args)
    key, mode = p["key"], p["mode"]
    if args.get(prefix + "key"):
        key, m = parse_key(args[prefix + "key"])
        mode = mode if m is None else m
        if mode != p["mode"]:
            raise ValueError(f"{p['name']} is {MODES.get(p['mode'], '?')}: the notes after a change between Min and Maj "
                             "are not known")
    src = None
    want = str(args.get(prefix + "chords") or "").strip().lower()
    if want and want != p["chords"].lower():
        rows, _ = _all(args)
        src = next((r for r in rows if r["chords"].lower() == want and r["mode"] == p["mode"]), None)
        if src is None:
            raise KeyError(f"no {MODES.get(p['mode'], '?')} preset uses chord set {args[prefix + 'chords']!r}, "
                           "so its notes are not known")
    return p, key, mode, table(p, key, src)


def _song_scale(args, key, mode):
    if not args.get("song_key"):
        return key_name(key, mode), scale_of(key, mode)
    pc, m = parse_key(args["song_key"])
    m = 0 if m is None else m
    return key_name(pc, m), scale_of(pc, m)


def _warn(p):
    out = []
    if p["transpose"]:
        out.append(f"this preset is transposed by {p['transpose']} semitones in its settings; how that adds to the notes "
                   "was not tested, check it by ear")
    if p["mode"] not in MODES:
        out.append("this preset has no Min/Maj setting (drums?)")
    return out


def show(p):
    return {"name": p["name"], "bank": p["bank"], "key": key_name(p["key"], p["mode"]), "chords": p["chords"],
            "samples": p["samples"], "fx": p["fx"], "macros": p["macros"]}


def _names(pcs, scale=None):
    return [KEYS[n] + ("!" if scale and n not in scale else "") for n in pcs]


# --- tools -----------------------------------------------------------------------------------------

def cmd_search(args):
    rows, bad = _all(args)
    if args.get("key"):
        pc, mode = parse_key(args["key"])
        rows = [p for p in rows if p["key"] == pc and mode in (None, p["mode"])]
    for field in ("bank", "chords", "samples", "fx"):
        if args.get(field):
            rows = [p for p in rows if str(args[field]).lower() in p[field].lower()]
    for word in str(args.get("query") or "").lower().split():
        rows = [p for p in rows
                if word in " ".join([p["name"], p["bank"], p["chords"], p["samples"], p["fx"]] + p["macros"]).lower()]
    out = {"found": len(rows), "presets": [show(p) for p in rows[:max(1, int(args.get("limit", 25)))]]}
    if bad:
        out["unreadable"] = bad[:20]
    return out


def cmd_chords(args):
    p, key, mode, rows = _setup(args)
    name, scale = _song_scale(args, key, mode)
    return {"preset": p["name"], "key": key_name(key, mode), "chords": args.get("chords") or p["chords"], "song_key": name,
            "keys": [{"note": k, "plays": _names(c, scale), "in_song_key": set(c) <= scale} for k, c in rows],
            "clean_keys": [k for k, c in rows if set(c) <= scale],
            "silent": "every other key, including the black keys between them", "warnings": _warn(p)}


def cmd_match(args):
    a, akey, amode, arows = _setup(args)
    b, bkey, bmode, brows = _setup(args, "layer_")
    name, scale = _song_scale(args, akey, amode)
    clean = [(k, set(c)) for k, c in brows if set(c) <= scale]
    out = []
    for k, c in arows:
        c = set(c)
        # shared notes first, then as few added notes as possible
        best = sorted(clean, key=lambda r: (-len(c & r[1]) / len(c | r[1]), r[0]))[:3]
        out.append({"note": k, "plays": _names(sorted(c), scale),
                    "layer": [{"note": n, "plays": _names(sorted(x)), "adds": _names(sorted(x - c)),
                               "match": round(len(c & x) / len(c | x), 2)} for n, x in best]})
    return {"preset": a["name"], "layer_preset": b["name"], "song_key": name, "same_chords": arows == brows,
            "layer_key": key_name(bkey, bmode), "keys": out, "warnings": _warn(a) + _warn(b)}


def cmd_check(args):
    p, key, mode, rows = _setup(args)
    name, scale = _song_scale(args, key, mode)
    chords, bad = dict(rows), []
    notes = [int(n) for n in args["notes"]]
    for n in sorted(set(notes)):
        if n not in chords:
            bad.append({"note": n, "problem": "silent", "times": notes.count(n),
                        "use": min(PLAY, key=lambda k: (abs(k - n), k))})
        elif not set(chords[n]) <= scale:
            bad.append({"note": n, "problem": "off key", "times": notes.count(n), "plays": _names(chords[n], scale)})
    return {"preset": p["name"], "song_key": name, "ok": not bad, "problems": bad,
            "clean_keys": [k for k, c in rows if set(c) <= scale], "warnings": _warn(p)}


def _controls(channel):
    """[(param, unique name, text)]; unused Kontakt slots are called '#053'."""
    seen, out = {}, []
    for q in api.plugin_params(channel, limit=128):
        name = str(q.get("name") or "").strip()
        if not name or re.fullmatch(r"#\d+", name):
            continue
        seen[name] = seen.get(name, 0) + 1
        out.append((q["param"], name if seen[name] == 1 else f"{name} {seen[name]}", str(q.get("text", "")).strip()))
    if not {"Half-Time", "Lofi", "Amb Lvl", "HMN Vel"} <= {n for _, n, _ in out}:
        raise RuntimeError(f"channel {channel} has no Playbox loaded")
    return out


def cmd_state(args):
    channel = api.plugin_channel(args, PLUGIN)
    return {"channel": channel, "controls": {n: t for _, n, t in _controls(channel)},
            "note": "Kontakt does not report the preset, key or chord set: ask the user or look at the plugin window"}


def _shown(text):
    """(number, unit) of a displayed value: '7.1k ms' -> (7100.0, 'ms'), 'off' -> (None, 'off')."""
    m = re.match(r"\s*([-+]?\d+(?:\.\d+)?)\s*(k?)\s*(.*?)\s*$", str(text).lower())
    if not m or m.group(3).startswith("/"):
        return None, str(text).strip().lower()
    return float(m.group(1)) * (1000 if m.group(2) else 1), m.group(3)


def _send(channel, param, value):
    api.call_tool("fl_plugin_set_params", {"index": channel, "slot": -1, "values": {str(param): value}})


def _display(channel, param):
    time.sleep(0.1)  # Kontakt's display follows a write with a short delay
    return next(t for i, _, t in _controls(channel) if i == param)


def _seek(channel, param, target):
    """Turn a control until its display reads target (all numeric Playbox controls rise with their value)."""
    lo, hi, best = 0.0, 1.0, None
    for _ in range(16):
        mid = (lo + hi) / 2
        _send(channel, param, mid)
        text = _display(channel, param)
        n = _shown(text)[0]
        if n is not None and (best is None or abs(n - target) < best[0]):
            best = (abs(n - target), mid)
        if n == target:
            return text
        if n is None or n < target:
            lo = mid
        else:
            hi = mid
    if best is None:
        return _display(channel, param)
    for value in (0.0, 1.0):  # the ends of the range are never a midpoint
        _send(channel, param, value)
        n = _shown(_display(channel, param))[0]
        if n is not None and abs(n - target) < best[0]:
            best = (abs(n - target), value)
    _send(channel, param, best[1])
    return _display(channel, param)


def _wanted(name, v, text):
    """('raw', 0..1) or ('shown', number). Strings with a unit are displayed values; bare numbers are 0-1."""
    if isinstance(v, bool):
        return "raw", float(v)
    if isinstance(v, str):
        s = v.strip().lower()
        if s in ("on", "off"):
            if text.strip().lower() not in ("on", "off"):
                raise ValueError(f"{name} shows {text!r}: it is not an on/off switch")
            return "raw", float(s == "on")
        n, unit = _shown(s)
        if n is not None and unit:
            now, have = _shown(text)
            if now is not None and have != unit:
                raise ValueError(f"{name} is shown in {have or 'plain numbers'}, not {unit}")
            return "shown", n
    try:
        v = float(v)
    except (TypeError, ValueError):
        raise ValueError(f"{name}: use a displayed value such as '40%' or '-6 dB', on/off, or 0-1") from None
    if not 0 <= v <= 1:
        raise ValueError(f"{name}: {v} is outside 0-1; add the unit for a displayed value")
    return "raw", v


def cmd_set(args):
    channel = api.plugin_channel(args, PLUGIN)
    ids = {"".join(n.lower().split()): (i, n, t) for i, n, t in _controls(channel)}
    plan = []
    for name, v in args["values"].items():  # check everything before the first change
        hit = ids.get("".join(str(name).lower().split()))
        if hit is None:
            raise KeyError(f"no control {name!r}; see fl_playbox_state")
        plan.append(hit + _wanted(hit[1], v, hit[2]))
    before, now, off = {}, {}, {}
    for param, name, text, kind, v in plan:
        before[name] = text
        if kind == "raw":
            _send(channel, param, v)
            now[name] = _display(channel, param)
        else:
            now[name] = _seek(channel, param, v)
            got = _shown(now[name])[0]
            if got is None or abs(got - v) > max(0.5, abs(v) * 0.02):
                off[name] = f"asked {v:g}, nearest is {now[name]}"
    return {"channel": channel, "before": before, "now": now, "not_reached": off,
            "note": "to undo, set the 'before' values again"}


def register(core):
    global api
    api = core
    _cache.update(root=None, files=None, presets={})
    text, ch = {"type": "string"}, {"type": "integer"}
    lib = {"type": "string", "description": "Playbox Library folder, only when it is not found by itself"}
    now = {"preset": {"type": "string", "description": "preset loaded in Playbox"},
           "key": {"type": "string", "description": "key shown in Playbox when it was changed, e.g. 'C# Min'"},
           "chords": {"type": "string", "description": "chord set shown in Playbox when it was changed, e.g. 'Glow'"},
           "song_key": {"type": "string", "description": "key of the song (default: the preset's key)"}, "library": lib}
    api.tool("fl_playbox_search", cmd_search, "Find Playbox presets by words, key ('C# Min'), chord set, samples, FX or bank. "
             "Presets with the same chord set AND key play the same chords, so they fit as layers.",
             {"query": text, "key": text, "bank": text, "chords": text, "samples": text, "fx": text,
              "limit": {"type": "integer", "default": 25}, "library": lib}, [], readonly=True)
    api.tool("fl_playbox_chords", cmd_chords, "The notes each of Playbox's 8 playable keys (60 62 64 65 67 69 71 72) sounds in a "
             "preset, and which keys stay in the song's key. Read this BEFORE writing notes for Playbox; all other keys are silent.",
             now, ["preset"], readonly=True)
    api.tool("fl_playbox_match", cmd_match, "For layering two Playbox sounds: per key of the first preset, the keys of the layer "
             "preset whose chord fits best and stays in the song's key.",
             dict(now, layer_preset=text, layer_key=text, layer_chords=text), ["preset", "layer_preset"], readonly=True)
    api.tool("fl_playbox_check", cmd_check, "Check the MIDI notes of a Playbox part: finds silent keys and keys whose chord leaves "
             "the song's key.", dict(now, notes={"type": "array", "items": {"type": "integer"}}), ["preset", "notes"], readonly=True)
    api.tool("fl_playbox_state", cmd_state, "Playbox's named controls on a Kontakt 8 channel and their displayed values.",
             {"channel": ch}, [], readonly=True)
    api.tool("fl_playbox_set", cmd_set, "Set Playbox controls by the value they display: values={'Macro A': '40%', 'Volume': '-6 dB', 'Half-Time': 'on'}. "
             "A bare number is the knob position 0-1. Returns the display before and after. A repeated name has a number: 'ME Att 2'.",
             {"channel": ch, "values": {"type": "object"}}, ["values"], readonly=False)
