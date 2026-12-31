#!/usr/bin/env python3
"""Builds Hugo's hand-made skin into plugins/Hugo/skins/ (the build copies it verbatim).

    python3 tools/build.py plugins/Hugo          # once, for build/params.json
    python3 plugins/Hugo/art/make_skins.py       # gen_ui.py + the changes below -> skins/
    python3 tools/build.py plugins/Hugo          # copies skins/

gen_ui.py makes the pages, bindings and Q-Link map from ui.json; this script then
  - moves every control into the four card columns on the right (vertical cells: knob, name, value);
  - draws the page backgrounds (scene + cards, names and headings in the comic font);
  - adds the scene layers on every page: Hugo (follows "Hugo Pose"), the cat ("Cat Pose"),
    the rising notes ("Notes Anim"), and the idle loops (tail, two candle flames);
  - replaces the kit images with hand-drawn ones and sets the Q-Link rectangles per column.
"""
import copy, json, os, shutil, subprocess, sys, tempfile
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
PROJ = os.path.dirname(HERE)
SDK = os.path.dirname(os.path.dirname(PROJ))
sys.path.insert(0, HERE)
import scene, panel  # noqa: E402

SLOT_X = [23, 343, 663, 983]
SLOT_Y = [45, 196, 346, 497]
P_HUGO, P_CAT, P_NOTES, P_ANIM = 43, 44, 45, 42

HEADINGS = {
    "MAIN":  {0: "Sound", 1: "Character", 2: "Felt & Noise", 3: "Piano"},
    "PIANO": {0: "Piano", 1: "Play", 2: "Noises", 3: "Character"},
    "DRIVE": {0: "Tape FX", 1: "Distortion"},
    "GLUE":  {0: "Glue Comp", 1: "Timing"},
    "SPACE": {0: "Spring", 1: "BBD Delay", 2: "Time"},
}
NOTES = {
    "DRIVE": {2: ["Tape FX:", "warm tape", "saturation,", "head bump,", "age & hiss."], 3: ["Distortion:", "Soft, Tube", "or Fuzz.", "Tone tames", "the fizz."]},
    "GLUE":  {2: ["Glue:", "a gentle bus", "compressor", "that holds the", "piano together."], 3: ["Auto release", "follows the", "playing."]},
    "SPACE": {3: ["Spring:", "a little tank", "that boings.", "BBD: a dark,", "wobbly delay."]},
}
SEG_CAPTIONS = {"Dist Type": ["Soft", "Tube", "Fuzz"], "Ratio": ["2:1", "4:1", "10:1"]}
NAME_FIX = {"Glue Thresh": "Threshold", "Glue Atk": "Attack", "Glue Rel": "Release", "Spring Dec": "Decay", "Spring Tone": "Tone",
            "Spring Mix": "Mix", "Delay Mix": "Mix", "Tape Mix": "Mix", "Dist Mix": "Mix", "Glue Mix": "Mix", "Tape Drive": "Drive",
            "Tape Age": "Age", "Tape Hiss": "Hiss", "Dist Drive": "Drive", "Dist Tone": "Tone", "Dist Type": "Type", "Delay Time": "Time",
            "Delay Sync": "Sync", "Delay Tone": "Tone", "Delay Mod": "Mod", "Master FX": "Master FX"}


def bounds(b):
    return "%d %d %d %d" % tuple(int(round(v)) for v in b)


def image_entry(name, img, nframes, handle, box, animated=False):
    data = {"version": 2, "imageType": "FilmStrip", "colour": "0", "image": img, "numFrames": nframes, "handleName": "Data"}
    if animated:
        data["animated"] = True
    return {"version": 2, "componentData": {"version": 1, "name": name, "type": "Image", "data": data},
            "handle remapping": {"version": 1, "map": [{"key": "Data", "value": "Parameter %d" % handle}]},
            "bounds": {"version": 1, "acceptsHWFocus": "No", "showWhenDataModelInvalid": "Show", "whenVisible": "Always",
                       "boundsType": "Absolute", "bounds": bounds((box[0], box[1], box[2] - box[0], box[3] - box[1]))}}


def scene_layers():
    L = [image_entry("cat tail", "hugo_tail.png", scene.TAIL_FRAMES, P_ANIM, scene.TAIL_BOX, animated=True),
         image_entry("hugo", "hugo_pose.png", scene.HUGO_POSES, P_HUGO, scene.HUGO_BOX),
         image_entry("cat", "hugo_cat.png", scene.CAT_POSES, P_CAT, scene.CAT_BOX),
         image_entry("notes", "hugo_notes.png", scene.NOTE_FRAMES, P_NOTES, scene.NOTES_BOX)]
    for k, (x, y) in enumerate(scene.FLAMES):
        box = (x - scene.FLAME_W / 2, y - scene.FLAME_H + 3, x + scene.FLAME_W / 2, y + 3)
        L.append(image_entry("flame %d" % k, "hugo_flame.png", scene.FLAME_FRAMES, P_ANIM, box, animated=True))
    return L


def fix_defs(tui):
    for d in tui["pageData"]["componentDefinitions"]["localComponentDefinitions"]:
        key, comps = d["key"], d["value"]["componentsData"]
        if key.startswith("knob") and "overlay" not in key:
            keep = []
            for c in comps:
                n = c["componentData"]["name"]
                if n == "name":
                    continue
                if n == "focus": c["bounds"]["bounds"] = bounds((0, 0, panel.CELL_W, panel.CELL_H))
                if n == "knob": c["bounds"]["bounds"] = bounds(panel.KNOB)
                if n == "value": value_label(c)
                keep.append(c)
            d["value"]["componentsData"] = keep
        elif key == "toggle":
            keep = []
            for c in comps:
                n = c["componentData"]["name"]
                if n == "name":
                    continue
                if n == "focus": c["bounds"]["bounds"] = bounds((0, 0, panel.CELL_W, panel.CELL_H))
                if n == "value": value_label(c)
                if c["componentData"]["type"] == "Button":
                    c["bounds"]["bounds"] = bounds(panel.TOGGLE)
                    c["componentData"]["data"]["onImage"] = "hugo_toggle_on.png"
                    c["componentData"]["data"]["offImage"] = "hugo_toggle_off.png"
                keep.append(c)
            d["value"]["componentsData"] = keep
        elif key.startswith("radio"):
            keep = []
            for c in comps:
                n = c["componentData"]["name"]
                if n == "name":
                    continue
                if n == "focus": c["bounds"]["bounds"] = bounds((0, 0, panel.CELL_W, panel.CELL_H))
                if n.startswith("seg "):
                    i = int(n.split()[1])
                    c["bounds"]["bounds"] = bounds(panel.SEGS[i])
                    c["componentData"]["data"]["onImage"] = "hugo_seg_on.png"
                    c["componentData"]["data"]["offImage"] = "hugo_seg_off.png"
                keep.append(c)
            d["value"]["componentsData"] = keep
        elif "overlay" in key:
            pass


def value_label(c):
    c["bounds"]["bounds"] = bounds(panel.VALUE)
    st = c["componentData"]["data"]["textStyle"]
    st["justification"] = "centred"
    st["font"]["height"] = 22.0
    st["colour"] = "ff2b201c"


def main():
    params = os.path.join(PROJ, "build", "params.json")
    if not os.path.exists(params):
        sys.exit("run tools/build.py plugins/Hugo first (needs build/params.json)")
    tmp = tempfile.mkdtemp()
    subprocess.check_call([sys.executable, os.path.join(SDK, "tools", "gen_ui.py"), "--params", params, "--ui", os.path.join(PROJ, "ui.json"),
                           "--out", tmp, "--assets-dir", os.path.join(PROJ, "assets"), "--quiet"])
    tui = json.load(open(os.path.join(tmp, "TUI.json")))
    qlinks = json.load(open(os.path.join(tmp, "Q-Links.json")))
    out = os.path.join(PROJ, "skins")
    if os.path.isdir(out):
        shutil.rmtree(out)
    os.makedirs(out)

    fix_defs(tui)
    layers = scene_layers()
    print("drawing the scene ...")
    bg = scene.background()
    for tab in tui["pageData"]["tabs"]:
        name = tab["tabName"]
        comps = tab["componentDefinition"]["componentsData"]
        new, cells, cols = [], [], {}
        for c in comps:
            cd = c["componentData"]
            if cd["type"] == "Label" and " seg " in cd["name"]:
                continue                               # captions are baked into the background
            x, y, w, h = [float(v) for v in c["bounds"]["bounds"].split()]
            col = min(range(4), key=lambda i: abs(SLOT_X[i] - x)); row = min(range(4), key=lambda i: abs(SLOT_Y[i] - y))
            c["bounds"]["bounds"] = bounds((panel.COL_X[col], panel.ROW_Y[row], panel.CELL_W, panel.CELL_H))
            kind = "seg" if cd["type"].startswith("radio") else ("toggle" if cd["type"] == "toggle" else "knob")
            label = NAME_FIX.get(cd["name"], cd["name"])
            cells.append((col, row, label, kind, SEG_CAPTIONS.get(cd["name"])))
            cols.setdefault(col, []).append(row)
            new.append(c)
        tab["componentDefinition"]["componentsData"] = copy.deepcopy(layers) + new
        img = "page_%s.png" % name.lower()
        for k in ("focussed", "unfocussed"):
            tab["componentDefinition"]["backgroundData"][k]["image"] = img
        # Q-Link rectangles: one per used column, evenly around its cells
        rects = []
        for col in range(4):
            if col not in cols:
                rects.append("0 0 0 0")
                continue
            r0, r1 = min(cols[col]), max(cols[col])
            y0 = panel.ROW_Y[r0] - 4; y1 = panel.ROW_Y[r1] + panel.CELL_H + 4
            rects.append(bounds((panel.COL_X[col] - 4, y0, panel.CELL_W + 8, y1 - y0)))
        tab["qlinkBoundsData"] = rects
        panel.page(bg, HEADINGS.get(name, {}), cells, NOTES.get(name), seed=len(name)).convert("RGB").save(os.path.join(out, img), optimize=True)
        print("  page", name)

    print("drawing the film strips ...")
    scene.strip([scene.hugo(p) for p in range(scene.HUGO_POSES)]).save(os.path.join(out, "hugo_pose.png"), optimize=True)
    scene.strip([scene.cat(p) for p in range(scene.CAT_POSES)]).save(os.path.join(out, "hugo_cat.png"), optimize=True)
    scene.strip([scene.notes(k) for k in range(scene.NOTE_FRAMES)]).save(os.path.join(out, "hugo_notes.png"), optimize=True)
    scene.strip([scene.tail(k) for k in range(scene.TAIL_FRAMES)]).save(os.path.join(out, "hugo_tail.png"), optimize=True)
    scene.strip([scene.flame(k) for k in range(scene.FLAME_FRAMES)]).save(os.path.join(out, "hugo_flame.png"), optimize=True)
    panel.knob_strip().save(os.path.join(out, "hugo_knob.png"), optimize=True)
    for k, im in panel.seg_images().items():
        im.save(os.path.join(out, "hugo_seg_%s.png" % k))
    for k, im in panel.toggle_images().items():
        im.save(os.path.join(out, "hugo_toggle_%s.png" % k))

    with open(os.path.join(out, "TUI.json"), "w") as f:
        json.dump(tui, f, indent=1)
    with open(os.path.join(out, "Q-Links.json"), "w") as f:
        json.dump(qlinks, f, indent=1)
    shutil.rmtree(tmp)
    print("wrote", out)


if __name__ == "__main__":
    main()
