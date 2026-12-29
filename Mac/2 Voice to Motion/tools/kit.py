"""Voice to Motion: a voice recording -> animated video. Steps: prep, check, preview, render."""
from motion import *

STEPS = {"prep": "listen to input/voice file, write a first plan.json", "check": "check plan.json", "preview": "small quick video + picture sheet (work/)",
         "render": "final video (output/)", "doctor": "check the installation"}
SIZES = {"9:16": (1080, 1920), "16:9": (1920, 1080), "1:1": (1080, 1080)}


def voice():
    v = [p for p in inside(INPUT, AUDIO_EXT | VIDEO_EXT) if not p.stem.lower().startswith("music")]
    if not v: stop("put your voice recording (mp3, wav, m4a) in the input folder.")
    if len(v) > 1: stop("more than one voice file in input/: " + ", ".join(p.name for p in v) + ". Keep one.")
    return v[0]


def length(p):
    import av
    with av.open(str(p)) as c: return float(c.duration) / 1e6


def script_lines(words):
    """input/script.txt = the exact text. Its spelling is used; the recognised words only give the timing."""
    f = INPUT / "script.txt"
    toks = re.sub(r"\[[^\]]*\]", " ", f.read_text(encoding="utf-8-sig")).split() if f.exists() else []
    if not toks: return lines_from(words), False
    st = align(toks, words, words[0]["s"], words[-1]["e"])
    ws = [{"w": t, "s": round(a, 3), "e": round(max(b, a + 0.05), 3)} for t, a, b in zip(toks, st, st[1:] + [words[-1]["e"]])]
    for w in ws:                                                # keep real pauses visible for the line breaks
        near = [x["e"] for x in words if abs(x["s"] - w["s"]) < 0.02]
        if near: w["e"] = round(min(w["e"], max(near[0], w["s"] + 0.05)), 3)
    return lines_from(ws), True


def prep(a):
    v = voice(); dur = length(v); words = transcribe(v, a.lang, a.model)
    caps, exact = script_lines(words)
    scenes, cur = [], []
    for i, c in enumerate(caps):
        cur.append(c); t0 = 0.0 if not scenes else scenes[-1]["to"]; nxt = caps[i + 1]["s"] if i + 1 < len(caps) else dur
        if nxt - t0 >= 5 or (c["text"][-1] in "।.?!" and nxt - t0 >= 3) or nxt == dur:
            scenes.append({"from": round(t0, 2), "to": round(nxt, 2), "type": "title", "text": cur[0]["text"], "said": " ".join(x["text"] for x in cur)}); cur = []
    if len(scenes) > 1 and scenes[-1]["to"] - scenes[-1]["from"] < 1.5: x = scenes.pop(); scenes[-1]["to"] = x["to"]; scenes[-1]["said"] += " " + x["said"]
    save_plan({"name": v.stem, "format": "9:16", "theme": "light", "accent": "#FFC21A", "show_captions": True, "music_volume": 0.12, "scenes": scenes, "captions": caps})
    transcript_txt([{"w": c["text"], "s": c["s"], "e": c["e"]} for c in caps], WORK / "transcript.txt")
    chat_prompt()
    print(f"\n{dur:.1f} s of voice, {len(scenes)} draft scenes, {len(caps)} caption lines -> plan.json" + ("" if exact else "\nNo input/script.txt found: correct the caption spelling by hand."))
    print("NEXT: improve the scenes in plan.json (see AGENTS.md), then run: preview")


def chat_prompt():
    (WORK / "chat_prompt.txt").write_text((ROOT / "CHAT-PROMPT.txt").read_text(encoding="utf-8") + "\n\n===== plan.json =====\n" + PLAN.read_text(encoding="utf-8"), encoding="utf-8")


def load():
    p, dur, errs, warns = load_plan(), length(voice()), [], []
    if p.get("format") not in SIZES: errs.append("format must be 9:16, 16:9 or 1:1")
    if not re.fullmatch(r"#[0-9A-Fa-f]{6}", p.get("accent", "")): errs.append("accent must be a colour like #FFC21A")
    sc = p.get("scenes") or []
    if not sc: errs.append("there are no scenes")
    check_scenes(sc, dur, errs, warns)
    for i, s in enumerate(sc):                                   # no holes: a scene stays until the next one starts
        if isinstance(s.get("from"), (int, float)) and isinstance(s.get("to"), (int, float)):
            s["from"] = 0.0 if i == 0 else s["from"]; s["to"] = dur + 1 if i + 1 == len(sc) else sc[i + 1].get("from", s["to"])
    if sc and sum(s.get("type") == "title" for s in sc) > max(2, len(sc) * 0.5): warns.append("more than half of the scenes are plain titles; use number, list, steps, compare, bars, image ...")
    for k, (x, y) in enumerate(zip(sc, sc[1:]), 1):
        if x.get("type") == y.get("type") != "title": warns.append(f"scenes {k} and {k + 1} have the same type")
    problems(errs, warns)
    return p, dur


def make(quick):
    p, dur = load(); W, H = SIZES[p["format"]]; fps = 15 if quick else 30; k = 0.5 if quick else 1.0
    sc = prepare(p["scenes"]); base = WORK / "motion.mkv"
    print("Drawing the scenes ...", flush=True)
    draw(sc, {"theme": p.get("theme", "light"), "accent": p["accent"], "bangla": is_bangla(p)}, (W, H), fps, 0, dur, base, k)
    rows, ass = caption_rows(timed_words(p.get("captions") or [], saved_words())), None
    if p.get("show_captions", True) and rows:
        ass = WORK / "captions.ass"; acc = p["accent"]
        write_ass(ass, (W, H), rows, 0.79 if H > W else 0.88, acc, light=lambda t: p.get("theme", "light") != "dark")
    out = WORK / "preview.mp4" if quick else next_out(p.get("name", "video"))
    compose(base, voice(), dur, out, ass, events=sounds(sc), music_volume=p.get("music_volume", 0.12), quick=quick)
    sheet(out, dur, WORK / "sheet.jpg", max(12, min(30, 6 * math.ceil(len(sc) * 1.5 / 6))))
    if not quick and rows: write_srt(out.with_suffix(".srt"), rows)
    base.unlink(); print(("PREVIEW: " if quick else "DONE: ") + str(out.relative_to(ROOT)))


if __name__ == "__main__":
    a = args(STEPS)
    {"prep": lambda: prep(a), "check": load, "preview": lambda: make(True), "render": lambda: make(False), "doctor": doctor}[a.step]()
