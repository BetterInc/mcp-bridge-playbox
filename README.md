# MCP Bridge Playbox

Free extension for **BetterFL MCP Bridge** that lets an AI assistant write parts for Native Instruments Playbox
in Kontakt 8 that are in key: it knows which notes every key of every preset plays.

Not affiliated with, endorsed by or supported by Native Instruments. "Playbox" and "Kontakt" name the products
this extension works with; you need your own installed and activated copy.

| Tool | What it does |
|---|---|
| `fl_playbox_search` | Find presets by words, key, chord set, samples, FX or bank |
| `fl_playbox_chords` | The notes each playable key sounds, and which keys stay in the song's key |
| `fl_playbox_match` | For layering two presets: which key of the second fits each key of the first |
| `fl_playbox_check` | Check the notes of a part for silent and off-key keys |
| `fl_playbox_state` | Playbox's named controls and their values |
| `fl_playbox_set` | Set controls by name, to the value they display: `{"Macro A": "40%", "Volume": "-6 dB", "Half-Time": "on"}`. Returns the values before and after |

**Status: 0.1.0, beta.** The preset reader was run on all 321 presets of Playbox 1.0.2, and its chords were compared with
rendered audio for a few presets. The tools themselves are tested outside FL Studio only.

## Good to know

- Only 8 keys sound: MIDI 60, 62, 64, 65, 67, 69, 71 and 72. Each plays a chord of up to 6 notes.
- The same key plays another chord in another preset. Two presets play the same chords when both their chord set and
  their key are the same.
- `!` behind a note means it is outside the song's key.

The lessons an assistant needs while working are in [data/rules.json](data/rules.json); BetterFL shows them by itself.
How the preset files are read, and how sure each point is: [docs/findings.md](docs/findings.md).

## Known limits

- Kontakt does not tell FL which preset, key or chord set is loaded. Tell the assistant, or let it look at the window.
- Presets, key and chord set cannot be changed by a call; do that in Playbox.
- Chords you edited by hand inside Playbox are not seen.
- A change between Min and Maj is refused, because the resulting notes are not known.
- 12 presets carry a transpose setting whose effect was not tested; the tools warn about it.

## Development

`python -m unittest discover tests` runs the tests on invented presets. Set `PLAYBOX_LIBRARY` to your Playbox Library folder
to also read every installed preset. No sample, preset or list of Native Instruments is in this repository.

## Install

Requires **BetterFL MCP Bridge** (FL Studio plugin) with **extension API 1**. The bridge only installs bundles signed
with BetterFL's key.

- Development copy: `powershell -File install.ps1`, then `fl_reload`.
- Once a release is published: `fl_extension_install` with
  `url = "https://github.com/BetterInc/mcp-bridge-playbox/releases/latest/download/mcp-bridge-playbox.bflx"`.

## Releasing

Push a tag `v<version>` matching `manifest.json`'s `version`. GitHub Actions packs `mcp-bridge-playbox.bflx`, signs it with the
`EXTENSION_SIGNING_KEY` repository secret and publishes it with its `.sig`. The key is never stored in this repository.

## License

MIT, see [LICENSE](LICENSE).
