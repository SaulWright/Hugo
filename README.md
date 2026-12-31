# Hugo

![Hugo](hugo.png)

![Hugo and his cat react to what you play](hugo-animation.gif)

A felt piano for Akai MPC standalone hardware, by Sun of a Pitch.
Soft, close and a little worn: a multisampled grand turned into a felt piano, with the small
noises of playing (fingernails on the keys, the key bed, the key coming back up, the pedal) and a
chain of old studio effects behind it. The panel shows Hugo at his little red piano with his cat,
and both react to what you play.

## Sound

- **Samples**: 111 multisamples (every ~3 semitones, 4 velocity layers PP / MP / MF / FF) taken from
  the *Splendid Grand Piano* and processed into a felt piano (key-tracked low-pass, softer attack,
  shorter decay). 16-bit mono, 44.1 kHz, about 47 MB in `Content/Samples/`. Loaded once per
  process and shared between instances.
- **Voices**: 20, with a smooth crossfade between velocity layers, a per-voice felt filter, decay,
  release and key panning (Width).
- **Noises** (synthesized, not sampled): Nails (fingernail clicks, Nail Tone for brightness),
  Keys (key-bed thump and key-up clack with damper), Pedal (pedal down and up).
- **Character**: Tape (wow, flutter and drift), Warmth (low shelf up, highs down, gentle
  asymmetric saturation), Grit (sample-rate and bit reduction), Dust (vinyl-like pops).
- **Master FX**, each with its own mix, in this order:
  1. Tape FX: drive, head bump, age (bandwidth) and hiss
  2. Distortion: Soft, Tube or Fuzz, with tone
  3. Glue Comp: threshold, ratio 2:1 / 4:1 / 10:1, attack, release (or Auto), makeup
  4. Spring Reverb: decay, tone, drip
  5. BBD Delay: time in ms or synced to the MPC tempo, feedback, tone (darker for long times), mod
- **Master FX** knob on MAIN: dry/wet of the whole effect chain.

## Pages

MAIN (sound, Master FX, volume, character, felt and noises, piano), PIANO, DRIVE (tape and
distortion), GLUE, SPACE (spring and delay). Controls sit in columns of four, one Q-Link column each.

## Presets (6)

Felt Soft, Felt Close, Felt Tape, Felt Dust, Felt Room, Felt Lullaby. They are also in the
**Sound** menu on MAIN: choosing a sound there sets all piano, noise and effect settings.

## Panel animation

Everything reacts only to notes that are played (pads, keyboard or the sequencer); note names are as
the MPC shows them (C3 = MIDI note 60).

- Hugo plays with his left or right hand or both: the keys under his fingers go down and little
  action ticks appear over the playing hand. He leans in on loud notes and holds on the pedal.
- Below C2 he leans back with heavy lids and a lopsided smile and nods slowly: he loves the bass.
- From C6 up he is shocked: wide eyes, an open mouth with a little drool, and a tear rolls down.
- The cat twitches an ear, looks up at loud notes and at the pedal. From C5 up it gets a fright:
  fur up, ears flat, wide eyes, shaking.
- Notes rise from the keys and float away while you play.
- The tail lies still most of the time and now and then swishes; the candle flames flicker.

This runs through hidden parameters that the plugin sets itself and reports to the host, so the MPC
redraws the pictures. Since version 1.0.1 it runs on an MPC One G2 (tested by the author).
**Animation** on MAIN turns it off.

## CPU and memory

About 0.5 % of one desktop core per block in the host simulator; expect noticeably more on the MPC,
mainly with many voices, long releases and the spring reverb. The samples take about 47 MB of
memory, once per process.

## Credits and licences

See [LICENSE](LICENSE) for the full terms.

- Code: MIT License, Sun of a Pitch.
- Hugo, his cat and the panel artwork: all rights reserved, Sun of a Pitch. They may be shared
  unchanged as part of the plugin. Hugo is the author's own character; the wall poster is an
  original drawing.
- Samples: Splendid Grand Piano, released into the public domain (via sfzinstruments),
  processed for Hugo.
- Fonts baked into the artwork only (no font files are shipped): the title uses PhatRave, the
  labels use Peanut by Royaltype. Patrick Hand (OFL) is included for the drawing scripts.

## Install on the MPC

Easiest: install Hugo with the Open MPC Plugin Manager (https://open-mpc.github.io/).
By hand:

1. Download `Hugo-1.0.1-mpc-sdk.zip` from this repository's Releases page and unzip it.
2. Copy the folder `Sun of a Pitch - VST - Hugo` into a folder named exactly `VST2 Plugins`
   at the top level of a USB stick or SD card.
3. The MPC needs MPC OS 3.10.1 or later, with Preferences → Enhancements (Beta) →
   Enable Enhancements and External Plugin Support turned on. Restart the MPC; Hugo is under
   External Plugins in the instrument browser. (Hugo is an instrument, so it does not run on the
   MPC Sample.)

## Build

This repository is one plugin project of the MPC Plugin SDK
(https://github.com/inmusic-software/mpc-plugin-builder-sdk). Clone the SDK, put this repository
in its `plugins/Hugo` folder, and run the commands from the SDK's root:

```
python3 tools/build.py plugins/Hugo
python3 tools/package.py plugins/Hugo
```

The touch UI in `skins/` is already generated and is used as it is. Only to change the artwork,
run `python3 plugins/Hugo/art/make_skins.py` first: it needs Python with Pillow and numpy, and the
fonts in `art/fonts/private/`, which are not in this repository because their licences do not
allow it.

## Project layout

- `plugin.json`: manifest (name, manufacturer, uid S7P2)
- `src/Hugo.cpp`: parameters, voices, noises, presets, animation; `src/HugoFx.h`: the effects
- `ui.json`: page layout used to generate the skin
- `art/`: drawing scripts for the panel and animations; `skins/`: the generated touch UI
- `Content/Samples/`: the samples and `map.txt`
