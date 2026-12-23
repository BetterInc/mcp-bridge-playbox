# What is known about Playbox presets

Seen in Playbox 1.0.2 (321 presets) with Kontakt 8.15.2.

| Point | How sure |
|---|---|
| A `.nksn` holds a `DSIN` block of type 0x73 with FastLZ-packed script settings, not encrypted | read in all 321 presets |
| Settings are stored as `u32 length` + `name value` | read in all 321 presets |
| `$CHORDS_KEY` 0-11 = C-B; `$CHORDS_MODE` 0 = Min | matches the plugin window |
| `$CHORDS_MODE` 1 = Maj | inferred; one preset has -1 |
| `%_cells__pitch`: 8 chords of 6 cells, MIDI notes; `%nsample_per_chord`: cells in use per chord | agrees with rendered audio of three presets |
| Kontakt drops repeated values at the end of an array | inferred from array lengths; consistent with the plugin window |
| The 8 chords sit on the white keys 60-72 | keys 60-71 rendered; 72 from the table only |
| Black keys are silent | rendered: only the tail of the previous key is heard |
| Changing the key moves all chords by the same interval | one preset rendered in another key; 140 of 142 chord sets agree between presets |
| Changing the chord set gives the chords other presets store for it | follows from the same comparison; not rendered |
| `%randctrl_params`: velocity, start, pan, time variation | matches the HMN controls |
| `$transpose_amount` (not 0 in 12 presets) | effect not tested |

The instrument itself, its samples and Kontakt's saved plugin state are protected. This extension does not touch them.
