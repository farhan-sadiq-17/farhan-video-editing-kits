"""Raw Cut: a long raw video -> (1) a clean cut without pauses, (2) short clips. Steps: prep, clean, captions, check, preview, render."""
from core import *

STEPS = {"prep": "listen to the video in input/, write the transcript + an empty plan.json", "clean": "whole video without pauses and without the \"drop\" parts (output/)",
         "captions": "after choosing clips: write their caption lines into plan.json", "check": "check plan.json", "preview": "small quick clips + picture sheets (work/)",
         "render": "final clips (output/)", "doctor": "check the installation"}
SIZES = {"9:16": (1080, 1920), "16:9": (1920, 1080), "1:1": (1080, 1080)}


def source():
    v = inside(INPUT, VIDEO_EXT)
    if not v: stop("put your video in the input folder.")
    if len(v) > 1: stop("more than one video in input/: " + ", ".join(p.name for p in v) + ". Keep one.")
    return v[0]


def prep(a):
    v = source(); info = media(v); words = transcribe(v, a.lang, a.model)
    transcript_txt(words, WORK / "transcript.txt")
    save_plan({"name": v.stem, "max_pause": 0.5, "accent": "#FFD400", "music_volume": 0.08, "drop": [], "clips": []})
    (WORK / "chat_prompt.txt").write_text((ROOT / "CHAT-PROMPT.txt").read_text(encoding="utf-8") + "\n\n===== transcript =====\n" + (WORK / "transcript.txt").read_text(encoding="utf-8"), encoding="utf-8")
    kept = sum(y - x for x, y in speech(words, 0.5))
    print(f"\n{info['w']}x{info['h']}, {info['dur'] / 60:.1f} min; {kept / 60:.1f} min without pauses. Transcript: work/transcript.txt")
    print("NEXT: run clean for a pause-free cut, or choose clips in plan.json (see AGENTS.md) and run: captions")


def spans(p, words, clip):
    """chosen ranges in play order, pauses and dropped parts removed"""
    sp = carve(speech(words, float(p.get("max_pause", 0.5))), p.get("drop") or []); out = []
    for a, b in clip["pieces"]: out += [[max(a, x), min(b, y)] for x, y in sp if min(b, y) - max(a, x) > 0.12]
    return out


def clean(a):
    p, v = load_plan(), source(); info = media(v); words = saved_words()
    parts = spans(p, words, {"pieces": [[0, info["dur"]]]})
    if not parts: stop("nothing is left after the cuts. Look at \"drop\".")
    even = lambda n: int(n // 2 * 2)
    print(f"Cutting {len(parts)} pieces ...", flush=True)
    base = WORK / "base.mkv"; tl, dur = cut(v, info, parts, (even(info["w"]), even(info["h"])), None, False, base, final=True)
    out = next_out(p["name"] + "_clean"); compose(base, base, dur, out, copy=True)
    base.unlink()
    write_srt(out.with_suffix(".srt"), caption_rows(timed_words(lines_from(words, 42, 9), words), tl))
    print(f"{info['dur'] / 60:.1f} min -> {dur / 60:.1f} min\nDONE: {out.relative_to(ROOT)}  (open it in CapCut, Premiere or Resolve for more work)")


def captions(a):
    p, words = load_plan(), saved_words(); new = 0
    check_clips(p, media(source())["dur"], False)
    for c in p["clips"]:
        if c.get("captions"): continue
        c["captions"] = [l for l in lines_from([w for w in words if any(x - 0.02 <= w["s"] < y for x, y in c["pieces"])])]; new += 1
    save_plan(p); print(f"Caption lines written for {new} clip(s). NEXT: correct the spelling in plan.json, then run: preview")


def check_clips(p, dur, need_caps=True):
    errs, warns, names = [], [], set()
    if not p.get("clips"): errs.append("no clips yet. Read work/transcript.txt and add clips (see AGENTS.md)")
    for n, c in enumerate(p.get("clips") or [], 1):
        w = f"clip {n}"; ps = c.get("pieces")
        if not c.get("name") or c["name"] in names: errs.append(f"{w}: needs its own \"name\"")
        names.add(c.get("name"))
        if not ps or not all(isinstance(x, list) and len(x) == 2 and all(isinstance(y, (int, float)) for y in x) and 0 <= x[0] < x[1] <= dur + 1 for x in ps):
            errs.append(f"{w}: pieces must be [[start, end], ...] in seconds inside the video (0 - {dur:.0f})"); continue
        if c.get("format", "9:16") not in SIZES: errs.append(f"{w}: format must be 9:16, 16:9 or 1:1")
        if c.get("layout", "frame") not in ("frame", "fill"): errs.append(f"{w}: layout must be frame or fill")
        L = sum(b - a for a, b in ps)
        if L < 8 or L > 180: warns.append(f"{w}: {L:.0f} s long; most clips work best at 20-90 s")
        if len((c.get("title") or "").replace("*", "").replace("|", "")) > 60: warns.append(f"{w}: long title, aim for under 45 letters")
        if need_caps and not c.get("captions"): warns.append(f"{w}: no caption lines. Run: captions")
    problems(errs, warns)


def make(quick):
    p, v = load_plan(), source(); info = media(v); check_clips(p, info["dur"]); words = saved_words()
    for n, c in enumerate(p["clips"], 1):
        W, H = SIZES[c.get("format", "9:16")]; frame = c.get("layout", "frame") == "frame" and H > W
        parts = spans(p, words, c)
        if not parts: stop(f"clip {n}: nobody speaks in these seconds.")
        print(f"\nClip {n} of {len(p['clips'])}: {c['name']}", flush=True)
        face = faces(v, spots_in(parts, 7)); k = 0.5 if quick else 1
        box = (W, 1080) if frame else (W, H); y0 = 430
        base = WORK / "base.mkv"; tl, dur = cut(v, info, parts, tuple(int(x * k) for x in box), face, not frame, base, quick)
        if frame:                                                # video in the middle, title above, captions below: nothing touches the face
            pic = WORK / "framed.mkv"
            ff(["-v", "error", "-i", base, "-vf", f"pad={int(W * k)}:{int(H * k)}:0:{int(y0 * k)}:color=0x14161C", "-c:v", "libx264", "-preset", "ultrafast", "-crf", "23" if quick else "14", "-c:a", "copy", pic])
            base.unlink(); base = pic
        rows = caption_rows(timed_words(c.get("captions") or [], words), tl); ass = WORK / "captions.ass"
        cy = 0.855 if frame else 0.76 if H > W else 0.88
        write_ass(ass, (W, H), rows, cy, p.get("accent", "#FFD400"), {"text": c.get("title"), "seconds": dur + 1 if frame else 3}, 0.135 if frame else 0.12)
        if frame and c.get("title") is None: print("CHECK: frame layout looks empty without a title.")
        out = WORK / f"preview_{n}.mp4" if quick else next_out(c["name"])
        compose(base, base, dur, out, ass, events=[(0, "whoosh", 0.4)] if c.get("title") else [], music_volume=p.get("music_volume", 0.08), quick=quick)
        base.unlink(); sheet(out, dur, WORK / f"sheet_{n}.jpg", 12)
        if not quick: write_srt(out.with_suffix(".srt"), rows)
        print(f"{'PREVIEW' if quick else 'DONE'}: {out.relative_to(ROOT)}  ({dur:.1f} s)")


if __name__ == "__main__":
    a = args(STEPS)
    {"prep": lambda: prep(a), "clean": lambda: clean(a), "captions": lambda: captions(a), "check": lambda: check_clips(load_plan(), media(source())["dur"]),
     "preview": lambda: make(True), "render": lambda: make(False), "doctor": lambda: doctor(False)}[a.step]()
