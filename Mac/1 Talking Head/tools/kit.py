"""Talking Head: one person talking to the camera -> edited video. Steps: prep, check, preview, render."""
from motion import *

STEPS = {"prep": "listen to the video in input/, write a first plan.json", "check": "check plan.json", "preview": "small quick video + picture sheet (work/)",
         "render": "final video (output/)", "doctor": "check the installation"}
SIZES = {"9:16": (1080, 1920), "16:9": (1920, 1080), "1:1": (1080, 1080)}


def source():
    v = inside(INPUT, VIDEO_EXT)
    if not v: stop("put your video in the input folder.")
    if len(v) > 1: stop("more than one video in input/: " + ", ".join(p.name for p in v) + ". Keep one.")
    return v[0]


def prep(a):
    v = source(); info = media(v); words = transcribe(v, a.lang, a.model); caps = lines_from(words)
    fmt = "9:16"
    face = faces(v, spots_in([(0, info["dur"])])); (WORK / "face.json").write_text(json.dumps(face))
    save_plan({"name": v.stem, "format": fmt, "max_pause": 0.4, "zoom": True, "accent": "#FFD400", "theme": "light", "caption_y": 0.76, "music_volume": 0.1,
               "drop": [], "title": {"text": "", "seconds": 3}, "scenes": [], "captions": caps})
    transcript_txt(words, WORK / "transcript.txt")
    (WORK / "chat_prompt.txt").write_text((ROOT / "CHAT-PROMPT.txt").read_text(encoding="utf-8") + "\n\n===== plan.json =====\n" + PLAN.read_text(encoding="utf-8"), encoding="utf-8")
    kept = sum(b - x for x, b in speech(words, 0.4))
    print(f"\n{info['w']}x{info['h']}, {info['dur']:.1f} s; {kept:.1f} s left after cutting the pauses; {len(caps)} caption lines -> plan.json")
    if not face: print("CHECK: no face found, the picture will be cut from the centre.")
    print("NEXT: correct the captions and add scenes in plan.json (see AGENTS.md), then run: preview")


def load():
    p, v = load_plan(), source(); info = media(v); errs, warns = [], []
    if p.get("format") not in SIZES: errs.append("format must be 9:16, 16:9 or 1:1")
    if not re.fullmatch(r"#[0-9A-Fa-f]{6}", p.get("accent", "")): errs.append("accent must be a colour like #FFD400")
    for d in p.get("drop") or []:
        if not (isinstance(d, list) and len(d) == 2 and d[0] < d[1]): errs.append(f"drop: {d} must be [start, end]")
    check_scenes(p.get("scenes") or [], info["dur"], errs, warns)
    if not p.get("captions"): errs.append("captions are missing")
    for c in p.get("captions") or []:
        if not all(k in c for k in ("s", "e", "text")): errs.append(f"caption needs s, e and text: {c}"); break
        if len(c["text"]) > 40: warns.append(f"long caption line at {c['s']} s, split it: {c['text'][:30]}...")
    problems(errs, warns)
    return p, v, info


def make(quick):
    p, v, info = load(); W, H = SIZES[p["format"]]; words = saved_words()
    parts = carve(speech(words, float(p.get("max_pause", 0.4))), p.get("drop") or [])
    if not parts: stop("nothing is left after the cuts. Look at \"drop\".")
    fj = WORK / "face.json"; face = json.loads(fj.read_text()) if fj.exists() else None
    print(f"Cutting {len(parts)} pieces ...", flush=True)
    k = 0.5 if quick else 1; box = (int(W * k), int(H * k)); base = WORK / "base.mkv"
    tl, dur = cut(v, info, parts, box, face, p.get("zoom", True), base, quick)
    # where is the face in the finished frame? text must stay off it
    top, chin = 0.0, 0.0
    if face:
        ch = min(info["h"], info["w"] * H / W) / 1.0; y = min(max(face[1] * info["h"] - ch * 0.4, 0), info["h"] - ch)
        top, chin = ((face[1] * info["h"] + s * face[3] * info["h"] * 0.62 - y) / ch for s in (-1, 1))
    cy = max(float(p.get("caption_y", 0.76)), min(0.86, chin + 0.06)); ty = 0.12 if top > 0.2 or not face else min(0.68, chin + 0.07)
    if cy > float(p.get("caption_y", 0.76)): print(f"CHECK: captions moved down to {cy:.2f} so they stay under the chin.")
    sc = []
    for s in p.get("scenes") or []:
        a, b = near_out(tl, s["from"]), near_out(tl, s["to"])
        if b - a < 0.8: print(f"CHECK: the scene at {s['from']} s was skipped, its moment is cut away."); continue
        sc.append({**s, "from": a, "to": b, "items": [{**x, **({"at": near_out(tl, x["at"])} if x.get("at") is not None else {})} for x in s.get("items") or []]})
    sc, over = prepare(sc), []
    opt = {"theme": p.get("theme", "light"), "accent": p["accent"], "bangla": is_bangla(p)}
    for s in sc:
        f = WORK / f"scene{s['n']}.mkv"; s["wipe"] = False
        # frame grid of the finished video
        a = round(s["from"] * info["fps"]) / info["fps"]; b = round(s["to"] * info["fps"]) / info["fps"]; s["from"] = a; s["to"] = b
        print(f"Drawing scene {s['n']} of {len(sc)} ...", flush=True)
        draw([s], opt, (W, H), info["fps"], a, b, f, k, True); over.append((f, a, b - a))
    rows = caption_rows(timed_words(p["captions"], words), tl); ass = WORK / "captions.ass"
    title = p.get("title") or {}
    if title.get("text"): title = {"text": title["text"], "seconds": float(title.get("seconds", 3))}
    if title.get("text") and sc and sc[0]["from"] < title["seconds"]: title["seconds"] = max(0.8, sc[0]["from"]); print("CHECK: the title ends early because a scene starts.")
    write_ass(ass, (W, H), rows, cy if H >= W else 0.88, p["accent"], title, ty,
              lambda t: p.get("theme", "light") != "dark" and any(s["from"] + 0.12 <= t < s["to"] for s in sc))
    out = WORK / "preview.mp4" if quick else next_out(p.get("name", "video"))
    ev = [(s["from"] - 0.05, "whoosh", 0.5) for s in sc] + [e for e in sounds(sc) if e[1] != "whoosh"]
    print("Putting it together ...", flush=True)
    compose(base, base, dur, out, ass, over, ev, p.get("music_volume", 0.1), quick=quick)
    sheet(out, dur, WORK / "sheet.jpg", 18)
    if not quick: write_srt(out.with_suffix(".srt"), rows)
    for f in [base] + [o[0] for o in over]: f.unlink()
    print(f"{info['dur']:.1f} s -> {dur:.1f} s"); print(("PREVIEW: " if quick else "DONE: ") + str(out.relative_to(ROOT)))


if __name__ == "__main__":
    a = args(STEPS)
    {"prep": lambda: prep(a), "check": load, "preview": lambda: make(True), "render": lambda: make(False), "doctor": doctor}[a.step]()
