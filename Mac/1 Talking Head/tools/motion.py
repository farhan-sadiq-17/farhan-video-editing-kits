"""Animated full-screen scenes: scene list (plan.json) -> video, drawn frame by frame in Chrome/Edge."""
import re, subprocess, threading
from core import *

TYPES = {"title": ("text",), "list": ("items",), "steps": ("items",), "number": ("value",), "compare": ("items",), "bars": ("items",), "quote": ("text",), "image": ("file",)}


def check_scenes(scenes, dur, errs, warns):
    prev = -1
    for n, s in enumerate(scenes, 1):
        w = f"scene {n}"
        if s.get("type") not in TYPES: errs.append(f"{w}: type must be one of {', '.join(TYPES)}"); continue
        for k in TYPES[s["type"]] + ("from", "to"):
            if s.get(k) in (None, "", []): errs.append(f"{w} ({s['type']}): \"{k}\" is missing")
        if not all(isinstance(s.get(k), (int, float)) for k in ("from", "to")): continue
        if s["to"] - s["from"] < 1: errs.append(f"{w}: must last at least 1 second")
        if s["from"] < prev - 0.01: errs.append(f"{w}: starts before the scene above it has ended")
        if s["from"] >= dur: errs.append(f"{w}: starts after the voice has ended ({dur:.1f} s)")
        prev = s["to"]
        if s["type"] == "number" and not isinstance(s.get("value"), (int, float)): errs.append(f"{w}: value must be a plain number, e.g. 25000")
        it = s.get("items") or []
        if "items" in TYPES[s["type"]]:
            if not isinstance(it, list) or not all(isinstance(x, dict) and x.get("label") for x in it): errs.append(f"{w}: every item needs a \"label\""); continue
            lim = 2 if s["type"] == "compare" else 5
            if len(it) > lim or s["type"] == "compare" and len(it) != 2: errs.append(f"{w}: {s['type']} takes {'exactly' if lim == 2 else 'at most'} {lim} items")
            if s["type"] == "bars" and not all(isinstance(x.get("value"), (int, float)) and x["value"] >= 0 for x in it): errs.append(f"{w}: every bar needs a number \"value\"")
            elif s["type"] == "bars" and not any(x["value"] for x in it): errs.append(f"{w}: all bars are 0")
            for x in it:
                if x.get("at") is not None and not (isinstance(x["at"], (int, float)) and s["from"] <= x["at"] < s["to"]): errs.append(f"{w}: item \"at\" must be a second between from and to")
                if len(x["label"]) > 45: warns.append(f"{w}: long label, shorten it: {x['label'][:30]}...")
        if s["type"] == "image" and s.get("file") and not (INPUT / "images" / s["file"]).exists(): errs.append(f"{w}: picture not found: input/images/{s['file']}")
        if len(str(s.get("text") or "")) > 90: warns.append(f"{w}: the text is long ({len(s['text'])} letters); aim for under 50")


def prepare(scenes):
    """give every item a start time, number the scenes"""
    out = []
    for n, s in enumerate(scenes):
        s = {**s, "n": n + 1, "wipe": n > 0}; it = s.get("items") or []; d = s["to"] - s["from"]
        first = s["from"] + (0.35 if s.get("text") else 0.1); step = min(0.9, max(0.15, (d - 1.2) / max(1, len(it))))
        s["at"] = [float(x["at"]) if x.get("at") is not None else first + step * i for i, x in enumerate(it)]
        out.append(s)
    return out


def sounds(scenes):
    ev = []
    for s in scenes:
        if s["n"] > 1: ev.append((s["from"] - 0.05, "whoosh", 0.5))
        ev += [(t, "pop", 0.55) for t in s["at"]]
        if s["type"] == "number": ev.append((s["from"] + 1.1, "ding", 0.5))
    return ev


def open_browser(p):
    for ch in ("chrome", "msedge", None):
        try: return p.chromium.launch(channel=ch) if ch else p.chromium.launch()
        except Exception: continue
    stop("no browser found. Install Google Chrome (or run setup again), then retry.")


def _worker(html, scenes, opt, size, scale, fps, a, b, dst, res, i):
    from playwright.sync_api import sync_playwright
    W, H = size
    try:
        with sync_playwright() as p:
            br = open_browser(p)
            pg = br.new_page(viewport={"width": W, "height": H}, device_scale_factor=scale)
            pg.goto(html.as_uri()); res[i]["over"] = pg.evaluate("([s,o])=>setup(s,o)", [scenes, opt])
            enc = subprocess.Popen([ffmpeg(), "-v", "error", "-y", "-f", "image2pipe", "-c:v", "mjpeg", "-framerate", str(fps), "-i", "-", "-vf", "scale=out_color_matrix=bt709:out_range=tv,format=yuv420p",
                                    "-c:v", "libx264", "-preset", "veryfast", "-crf", "14", str(dst)], stdin=subprocess.PIPE)
            for f in range(a, b):
                pg.evaluate("t=>seek(t)", f / fps); enc.stdin.write(pg.screenshot(type="jpeg", quality=94))
                res[i]["done"] = f - a + 1
            enc.stdin.close(); enc.wait(); br.close()
            if enc.returncode: raise RuntimeError("the encoder stopped")
            res[i]["ok"] = True
    except SystemExit: res[i]["err"] = "no browser found. Install Google Chrome and retry."
    except Exception as e: res[i]["err"] = str(e)[:400]


def draw(scenes, opt, size, fps, start, end, dst, scale=1.0, quiet=False):
    """frames [start, end) of the scene timeline -> silent video dst"""
    import time
    a, b = round(start * fps), round(end * fps); n = b - a
    k = 1 if n < 90 else min(3, max(1, (os.cpu_count() or 4) // 3)); cuts = [a + n * i // k for i in range(k + 1)]
    parts = [dst.with_name(f"{dst.stem}_{i}.mkv") for i in range(k)]; res = [{"done": 0} for _ in range(k)]
    th = [threading.Thread(target=_worker, args=(ROOT / "tools" / "motion.html", scenes, opt, size, scale, fps, cuts[i], cuts[i + 1], parts[i], res, i), daemon=True) for i in range(k)]
    for t in th: t.start()
    last = time.time()
    while any(t.is_alive() for t in th):
        time.sleep(0.2)
        if time.time() - last > 15 and not quiet: last = time.time(); print(f"  drawn {sum(r['done'] for r in res)} of {n} frames", flush=True)
    for r in res:
        if not r.get("ok"): stop("drawing the scenes failed: " + r.get("err", "unknown reason"))
    for s in res[0].get("over") or []: print(f"CHECK: scene {s} has too much text and was shrunk a lot. Shorten it.")
    lst = dst.with_suffix(".txt"); lst.write_text("".join(f"file '{p.name}'\n" for p in parts), encoding="utf-8")
    ff(["-v", "error", "-f", "concat", "-safe", "0", "-i", lst.name, "-c", "copy", dst.name], cwd=dst.parent)
    for p in parts + [lst]: p.unlink()


def is_bangla(plan): return bool(re.search(r"[\u0980-\u09FF]", json.dumps(plan.get("captions") or plan.get("scenes") or "", ensure_ascii=False)))
