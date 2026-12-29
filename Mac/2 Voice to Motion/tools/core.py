"""Shared helpers for every kit in this series. Runs the same on Windows and macOS.
You normally do not need to edit this file - edit plan.json instead."""
import difflib, json, math, os, re, subprocess, sys, wave
from pathlib import Path

for _s in (sys.stdout, sys.stderr):
    try: _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception: pass

ROOT = Path(__file__).resolve().parent.parent
INPUT, WORK, OUTPUT, FONTS, SFX = (ROOT / n for n in ("input", "work", "output", "fonts", "sfx"))
for _d in (INPUT, WORK, OUTPUT): _d.mkdir(exist_ok=True)
PLAN = ROOT / "plan.json"
VIDEO_EXT = {".mp4", ".mov", ".m4v", ".mkv", ".avi", ".webm", ".mts"}
AUDIO_EXT = {".mp3", ".wav", ".m4a", ".aac", ".ogg", ".flac"}
SR = 48000
# Bangla speech model: BengaliAI competition winner (tugstugi), Apache-2.0, converted for faster-whisper
BANGLA = ("SayedShaun/bengali-whisper-medium-ct2", "32da13b97a574b1265c90cced9c90b440fe4b557")
os.environ.setdefault("HF_HUB_DISABLE_XET", "1")          # the newer downloader can hang; plain download is reliable
os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1"); os.environ.setdefault("HF_HUB_VERBOSITY", "error")


def stop(msg):
    print("\nSTOP: " + msg)
    sys.exit(1)


def ffmpeg():
    import imageio_ffmpeg
    return imageio_ffmpeg.get_ffmpeg_exe()


def ff(args, cwd=None, capture=False):
    """Run ffmpeg. File names inside filters are always relative to cwd, so odd Windows paths cannot break them."""
    r = subprocess.run([ffmpeg(), "-hide_banner", "-nostdin", "-y"] + [str(a) for a in args], cwd=cwd,
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    if r.returncode and not capture:
        stop("ffmpeg failed:\n" + r.stderr[-1500:])
    return r.stderr


def inside(folder, exts):
    return sorted(p for p in folder.iterdir() if p.suffix.lower() in exts and not p.name.startswith("."))


# ------------------------------------------------------------------ media facts
def media(path):
    """width/height as displayed, fps, duration, HDR yes/no"""
    import av
    with av.open(str(path)) as c:
        dur = float(c.duration or 0) / 1e6
        if not c.streams.audio: stop(f"{path.name} has no sound track. This kit works from the spoken words.")
        if not c.streams.video: return {"dur": dur}
        v = c.streams.video[0]
        rate, trc = float(v.average_rate or 30), int(getattr(v.codec_context, "color_trc", 0) or 0)
    f = WORK / "_probe.jpg"                               # one real frame shows the size after phone rotation
    ff(["-v", "error", "-ss", f"{dur * 0.3:.2f}", "-i", path, "-frames:v", "1", f])
    d, i = f.read_bytes(), 2
    while not 0xC0 <= d[i + 1] <= 0xC2: i += 2 + int.from_bytes(d[i + 2:i + 4], "big")
    h, w = int.from_bytes(d[i + 5:i + 7], "big"), int.from_bytes(d[i + 7:i + 9], "big")
    f.unlink()
    fps = min((24, 25, 30), key=lambda x: abs(x - (rate / 2 if rate > 45 else rate)))
    return {"w": w, "h": h, "fps": fps, "dur": dur, "hdr": trc in (16, 18)}


HDR = "zscale=t=linear:npl=203,format=gbrpf32le,zscale=p=bt709,tonemap=mobius:desat=0,zscale=t=bt709:m=bt709:r=tv,"


def read_wav(path):
    import numpy as np
    with wave.open(str(path)) as w:
        a = np.frombuffer(w.readframes(w.getnframes()), "<i2").astype("float32") / 32768
        return a.reshape(-1, w.getnchannels()).mean(1), w.getframerate()


def write_wav(path, a, sr=SR):
    import numpy as np
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(sr)
        w.writeframes((np.clip(a, -1, 1) * 32767).astype("<i2").tobytes())


# ------------------------------------------------------------------ words
def read_srt(path):
    """An .srt next to the media replaces speech recognition. Words are spread over each line by length."""
    out = []
    for block in re.split(r"\n\s*\n", path.read_text(encoding="utf-8-sig").replace("\r", "")):
        m = re.search(r"(\d+):(\d+):(\d+)[,.](\d+)\s*-->\s*(\d+):(\d+):(\d+)[,.](\d+)\s*\n(.+)", block, re.S)
        if not m: continue
        g = [int(x) for x in m.groups()[:8]]
        a, b = (g[i] * 3600 + g[i + 1] * 60 + g[i + 2] + g[i + 3] / 1000 for i in (0, 4))
        toks = re.sub(r"<[^>]+>", "", m.group(9)).split()
        total, t = sum(len(x) + 1 for x in toks), a
        for x in toks:
            d = (b - a) * (len(x) + 1) / total
            out.append({"w": x, "s": round(t, 3), "e": round(t + d, 3)}); t += d
    return out


def transcribe(path, lang, model):
    """-> [{w, s, e}] in seconds. Saved in work/words.json, so a second run is instant."""
    st = path.stat(); key = f"{path.name}|{st.st_size}|{int(st.st_mtime)}|{lang}|{model}"
    cache, srt = WORK / "words.json", inside(INPUT, {".srt"})
    wav = WORK / "voice16k.wav"
    ff(["-v", "error", "-i", path, "-vn", "-ac", "1", "-ar", "16000", "-af", "highpass=f=70", wav])
    if srt:
        print(f"Using {srt[0].name} for the words (speech recognition skipped).")
        ws = read_srt(srt[0]); cache.write_text(json.dumps({"key": "srt", "words": ws}, ensure_ascii=False), encoding="utf-8"); return ws
    if cache.exists():
        c = json.loads(cache.read_text(encoding="utf-8"))
        if c.get("key") == key: return c["words"]
    print(f"Listening to the voice (language {lang}). The first run also downloads the speech model (0.8 - 3 GB) ...", flush=True)
    import logging, ctranslate2
    ctranslate2.set_log_level(logging.ERROR)
    from faster_whisper import WhisperModel
    where = model
    if model == "bangla":
        from huggingface_hub import snapshot_download
        try: where = snapshot_download(BANGLA[0], revision=BANGLA[1], local_files_only=True)
        except Exception: where = snapshot_download(BANGLA[0], revision=BANGLA[1])
    m = WhisperModel(where, device="cpu", compute_type="int8", cpu_threads=max(4, (os.cpu_count() or 4) // 2))
    audio, sr = read_wav(wav); parts = []                    # short pieces cut at pauses: long ones make the model skip words
    for a, b in speech([], 0.3, 0.15):
        while b - a > 17: parts.append([a, a + 15]); a += 15
        if parts and b - parts[-1][0] <= 16 and a - parts[-1][1] < 1: parts[-1][1] = b
        else: parts.append([a, b])
    total, half = len(audio) / sr, WORK / "words_part.json"    # stopped half-way? the next run goes on from there
    old = json.loads(half.read_text(encoding="utf-8")) if half.exists() else {}
    ws, done = (old["words"], old["done"]) if old.get("key") == key else ([], 0)
    shown = 0
    for n, (a, b) in enumerate(parts):
        if n < done: continue
        for s in m.transcribe(audio[int(a * sr):int(b * sr)], language=None if lang == "auto" else lang, word_timestamps=True,
                              condition_on_previous_text=False, beam_size=1 if model == "bangla" else 3, temperature=[0, 0.4], compression_ratio_threshold=3.4 if model == "bangla" else 2.4, max_new_tokens=430, chunk_length=17 if model == "bangla" else None,
                              without_timestamps=model == "bangla")[0]:      # with timestamps the Bangla model loses the first word
            for w in s.words or []:
                t = w.word.replace("\ufffd", "").strip()
                if t: ws.append({"w": t, "s": round(a + w.start, 3), "e": round(min(a + w.end, b), 3)})
            if ws and ws[-1]["e"] > b - 0.7: break           # nothing but silence is left in this piece
        half.write_text(json.dumps({"key": key, "done": n + 1, "words": ws}, ensure_ascii=False), encoding="utf-8")
        if b - shown > 20: shown = b; print(f"  {int(b) // 60}:{int(b) % 60:02d} of {int(total) // 60}:{int(total) % 60:02d}", flush=True)
    if not ws: stop("no speech was found in this file.")
    cache.write_text(json.dumps({"key": key, "words": ws}, ensure_ascii=False), encoding="utf-8")
    half.unlink(missing_ok=True)
    return ws


def saved_words():
    f = WORK / "words.json"
    if not f.exists(): stop("run the prep step first.")
    return json.loads(f.read_text(encoding="utf-8"))["words"]


def norm(w): return re.sub(r"[^\w\u0980-\u09FF]", "", w).lower()


def align(tokens, cand, a, b):
    """start time for every token of a corrected text, using the recognised words as anchors"""
    n = len(tokens)
    if len(cand) == n: return [max(a, c["s"]) for c in cand]
    st = [None] * n
    sm = difflib.SequenceMatcher(None, [norm(t) for t in tokens], [norm(c["w"]) for c in cand], autojunk=False)
    for m in sm.get_matching_blocks():
        for k in range(m.size): st[m.a + k] = max(a, cand[m.b + k]["s"])
    if n and st[0] is None: st[0] = cand[0]["s"] if cand and a <= cand[0]["s"] < b else a
    i = 0
    while i < n:
        j = i + 1
        while j < n and st[j] is None: j += 1
        end, L, u = (st[j] if j < n else b), [len(t) + 1 for t in tokens[i:j]], st[i]
        for q in range(i, j): st[q] = u; u += max(0, end - st[i]) * L[q - i] / sum(L)
        i = j
    return st


def lines_from(words, max_chars=22, max_words=5):
    """recognised words -> short caption lines, cut at pauses and sentence ends"""
    out, cur = [], []
    for i, w in enumerate(words):
        cur.append(w)
        nxt = words[i + 1] if i + 1 < len(words) else None
        text = " ".join(x["w"] for x in cur)
        if not nxt or nxt["s"] - w["e"] > 0.45 or w["w"][-1] in "।.?!" or len(cur) >= max_words or len(text) + len(nxt["w"]) > max_chars:
            out.append({"s": cur[0]["s"], "e": round(max(w["e"], cur[0]["s"] + 0.2), 3), "text": text}); cur = []
    return out


def transcript_txt(words, path):
    rows = [f"{l['s']:8.2f} - {l['e']:7.2f}  {l['text']}" for l in lines_from(words, 60, 12)]
    path.write_text("start - end (seconds)  text\n" + "\n".join(rows) + "\n", encoding="utf-8")


def timed_words(captions, words):
    """caption lines from the plan -> words with times; *word* = highlighted"""
    out = []
    for n, l in enumerate(captions):
        toks = l["text"].split()
        if not toks: continue
        cand = [w for w in words if l["s"] - 0.05 <= w["s"] < l["e"]]
        for t, s, nx in zip(toks, *(lambda st: (st, st[1:] + [l["e"]]))(align([t.strip("*") for t in toks], cand, l["s"], l["e"]))):
            out.append({"w": t.replace("*", ""), "hl": "*" in t, "s": s, "e": max(nx, s + 0.05), "line": n})
    return out


# ------------------------------------------------------------------ speech / pauses
def speech(words, max_pause, pad=0.1):
    """[(a, b)] parts of the source where somebody talks; pauses longer than max_pause fall out"""
    import numpy as np
    a, sr = read_wav(WORK / "voice16k.wav"); hop = sr // 50
    n = len(a) // hop
    db = 20 * np.log10(np.sqrt((a[:n * hop].reshape(n, hop) ** 2).mean(1)) + 1e-6)
    lo, hi = np.percentile(db, 10), np.percentile(db, 92)
    on = db > (lo + 0.35 * (hi - lo) if hi - lo > 12 else -200)
    for w in words: on[int(w["s"] * 50):int(min(w["e"], w["s"] + 0.3) * 50) + 1] = True
    d = np.flatnonzero(np.diff(np.r_[0, on.astype(int), 0]))
    out = []
    for s, e in zip((d[::2] / 50).tolist(), (d[1::2] / 50).tolist()):
        if e - s < 0.08: continue
        s, e = max(0, s - pad), min(n / 50, e + pad)
        if out and s - out[-1][1] <= max(0, max_pause - 2 * pad): out[-1][1] = e
        else: out.append([s, e])
    return out


def carve(parts, drop):
    for a, b in drop:
        parts = [p for x, y in parts for p in ([[x, y]] if y <= a or x >= b else [[x, min(y, a)], [max(x, b), y]]) if p[1] - p[0] > 0.12]
    return parts


# ------------------------------------------------------------------ cutting
def faces(path, spots):
    """median face (x, y, w, h as 0-1) over some moments, or None"""
    import numpy as np
    pics = []
    for i, t in enumerate(spots):
        f = WORK / f"_face{i}.jpg"; f.unlink(missing_ok=True)
        ff(["-v", "error", "-ss", f"{t:.2f}", "-i", path, "-frames:v", "1", "-vf", "scale=640:-2", f], capture=True)
        if f.exists(): pics.append(f)
    r = subprocess.run([sys.executable, str(ROOT / "tools" / "face.py")] + [str(f) for f in pics], capture_output=True, text=True, errors="replace")
    for f in pics: f.unlink()
    if r.returncode: stop("face detection failed:\n" + r.stderr[-600:])
    found = json.loads(r.stdout)
    return [float(v) for v in np.median(np.array(found), 0)] if len(found) >= max(1, len(spots) // 4) else None


def spots_in(pieces, n=9):
    total = sum(b - a for a, b in pieces); out = []
    for k in range(n):
        t = total * (k + 0.5) / n
        for a, b in pieces:
            if t < b - a: out.append(a + t); break
            t -= b - a
    return out


def cut(src, info, pieces, box, face, zoom, dst, quick=False, final=False):
    """Cut the pieces, crop them to box (w, h) around the face, join them -> dst (.mkv). Returns the timeline."""
    bw, bh = box; W, H, fps = info["w"], info["h"], info["fps"]
    tmp = WORK / "parts"; tmp.mkdir(exist_ok=True)
    for old in tmp.iterdir(): old.unlink()
    tl, frames = [], 0
    for i, (a, b) in enumerate(pieces):
        nf = max(2, round((b - a) * fps)); z = (1.0, 1.08)[i % 2] if zoom else 1.0
        ch = min(H, W * bh / bw) / z; cw = ch * bw / bh
        fx, fy = (face[0], face[1]) if face else (0.5, 0.42)
        x, y = min(max(fx * W - cw / 2, 0), W - cw), min(max(fy * H - ch * 0.4, 0), H - ch)
        cw, ch, x, y = (int(v // 2 * 2) for v in (cw, ch, x, y))
        ff(["-v", "error", "-ss", f"{a:.4f}", "-t", f"{nf / fps + 0.5:.3f}", "-i", src, "-filter_complex",
            f"[0:v:0]setpts=PTS-STARTPTS,fps={fps},tpad=stop_mode=clone:stop_duration=1,trim=end_frame={nf},crop={cw}:{ch}:{x}:{y},"
            f"{HDR if info['hdr'] else ''}scale={bw}:{bh},setsar=1,format=yuv420p[v];"
            f"[0:a:0]aresample={SR},aformat=channel_layouts=mono,apad,atrim=end_sample={round(nf / fps * SR)},asetpts=PTS-STARTPTS,"
            f"afade=t=in:d=0.015,afade=t=out:st={nf / fps - 0.02:.3f}:d=0.02[a]",
            "-map", "[v]", "-map", "[a]", "-c:v", "libx264", "-preset", "veryfast" if final else "ultrafast", "-crf", "19" if final else "23" if quick else "14",
            "-c:a", "pcm_s16le", "-r", fps, tmp / f"p{i:04d}.mkv"])
        tl.append({"a": a, "b": a + nf / fps, "o": frames / fps}); frames += nf
        if len(pieces) > 20 and i % 20 == 19: print(f"  cut {i + 1} of {len(pieces)}", flush=True)
    (tmp / "list.txt").write_text("".join(f"file 'p{i:04d}.mkv'\n" for i in range(len(pieces))), encoding="utf-8")
    ff(["-v", "error", "-f", "concat", "-safe", "0", "-i", "list.txt", "-c", "copy", dst], cwd=tmp)
    for old in tmp.iterdir(): old.unlink()
    return tl, frames / fps


def to_out(tl, t):
    """source second -> second in the cut video (None = that moment was cut away)"""
    for p in tl:
        if p["a"] <= t < p["b"]: return p["o"] + t - p["a"]


def near_out(tl, t):
    x = to_out(tl, t)
    if x is not None: return x
    later = [p for p in tl if p["a"] >= t]
    return later[0]["o"] if later else tl[-1]["o"] + tl[-1]["b"] - tl[-1]["a"]


# ------------------------------------------------------------------ captions (.ass, burned in; .srt next to the video)
def ass_time(t): t = max(0, round(t * 100)); return f"{t // 360000}:{t // 6000 % 60:02d}:{t // 100 % 60:02d}.{t % 100:02d}"
def ass_col(h): h = h.lstrip("#"); return f"&H00{h[4:6]}{h[2:4]}{h[0:2]}".upper()
def clean(t): return t.replace("{", "(").replace("}", ")").replace("\\", "/")


def caption_rows(words, tl=None):
    """timed words -> caption rows in output time. With tl, every played piece takes the words that lie inside it."""
    rows = []
    for k, p in enumerate(tl or [{"a": 0, "b": 1e9, "o": 0}]):
        for w in words:
            if p["a"] - 0.02 <= w["s"] < p["b"] - 0.03:
                s = p["o"] + max(0, w["s"] - p["a"]); e = p["o"] + min(w["e"], p["b"]) - p["a"]
                if not rows or rows[-1]["id"] != (k, w["line"]) and not (rows[-1]["id"][1] == w["line"] and rows[-1]["id"][0] == k - 1 and tl[k - 1]["b"] <= p["a"] + 0.01):
                    rows.append({"id": (k, w["line"]), "words": []})
                rows[-1]["id"] = (k, w["line"]); rows[-1]["words"].append({**w, "s": s, "e": max(e, s + 0.05)})
    for i, r in enumerate(rows):
        r["s"] = r["words"][0]["s"]; r["e"] = r["words"][-1]["e"] + 0.25
        if i + 1 < len(rows): r["e"] = min(r["e"], rows[i + 1]["words"][0]["s"])
    return rows


def write_ass(path, size, rows, y, accent="#FFD400", title=None, title_box=None, light=None):
    """light(second) = True while the background is light: dark letters with a marker colour instead of white letters"""
    W, H = size; fs = round(min(W, H) * 0.094)
    ink, white = "&H00171A1C", "&H00FFFFFF"
    acc = ass_col(accent)
    letters = len(re.sub(r"[*|]", "", (title or {}).get("text") or "")); ts = max(0.85, min(1.3, 1.3 * 34 / max(1, letters)))   # long titles get smaller, so they stay off the face
    head = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {W}
PlayResY: {H}
WrapStyle: 0
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name,Fontname,Fontsize,PrimaryColour,SecondaryColour,OutlineColour,BackColour,Bold,Italic,Underline,StrikeOut,ScaleX,ScaleY,Spacing,Angle,BorderStyle,Outline,Shadow,Alignment,MarginL,MarginR,MarginV,Encoding
Style: Cap,Hind Siliguri,{fs},{white},{white},&H00101010,&H80000000,-1,0,0,0,100,100,0,0,1,{fs * 0.075:.1f},0,5,{W // 14},{W // 14},0,1
Style: Title,Hind Siliguri,{round(fs * ts)},&H00FFFFFF,&H00FFFFFF,&H00101010,&H00101010,-1,0,0,0,100,100,0,0,1,{fs * 0.085:.1f},0,5,{W // 14},{W // 14},0,1

[Events]
Format: Layer,Start,End,Style,Name,MarginL,MarginR,MarginV,Effect,Text
"""
    ev = []
    for r in rows:
        for i, w in enumerate(r["words"]):
            a = r["s"] if i == 0 else w["s"]; b = r["words"][i + 1]["s"] if i + 1 < len(r["words"]) else r["e"]
            if b - a < 0.01: continue
            lit = bool(light and light((a + b) / 2)); base = f"\\c{ink}\\bord0" if lit else ""
            on, off = (f"{{\\3c{acc}\\bord{fs * 0.13:.0f}}}", "{\\bord0}") if lit else (f"{{\\c{acc}}}", f"{{\\c{white}}}")
            txt = " ".join(on + clean(x["w"]) + off if j == i or x["hl"] else clean(x["w"]) for j, x in enumerate(r["words"]))
            pop = "\\fscx88\\fscy88\\t(0,110,\\fscx100\\fscy100)" if i == 0 else ""
            ev.append(f"Dialogue: 1,{ass_time(a)},{ass_time(b)},Cap,,0,0,0,,{{\\pos({W // 2},{round(H * y)}){base}{pop}}}{txt}")
    if title and title.get("text"):
        parts = re.split(r"(\*[^*]+\*)", clean(title["text"]).replace("|", "\\N"))
        txt = "".join(f"{{\\c{acc}}}{p[1:-1]}{{\\c&H00FFFFFF}}" if p.startswith("*") and len(p) > 2 else p for p in parts)
        ev.append(f"Dialogue: 2,{ass_time(0)},{ass_time(title['seconds'])},Title,,0,0,0,,{{\\pos({W // 2},{round(H * title_box)})\\fscx80\\fscy80\\t(0,160,\\fscx100\\fscy100)\\fad(0,160)}}{txt}")
    path.write_text(head + "\n".join(ev) + "\n", encoding="utf-8")


def write_srt(path, rows):
    def f(t): ms = round(max(0, t) * 1000); return f"{ms // 3600000:02d}:{ms // 60000 % 60:02d}:{ms // 1000 % 60:02d},{ms % 1000:03d}"
    path.write_text("\n".join(f"{i}\n{f(r['s'])} --> {f(r['e'])}\n{' '.join(w['w'] for w in r['words'])}\n" for i, r in enumerate(rows, 1)), encoding="utf-8")


def fonts_here():
    d = WORK / "fonts"; d.mkdir(exist_ok=True)
    for f in FONTS.glob("*.ttf"):
        if not (d / f.name).exists(): (d / f.name).write_bytes(f.read_bytes())


# ------------------------------------------------------------------ sound
def sfx_track(events, dur, path):
    """events = [(second, name, volume)] -> one wav"""
    import numpy as np
    out = np.zeros(int((dur + 1) * SR), "float32")
    for t, name, vol in events:
        a, _ = read_wav(SFX / f"{name}.wav"); i = int(max(0, t) * SR); a = a[:max(0, len(out) - i)]
        out[i:i + len(a)] += a * vol
    write_wav(path, out[:int(dur * SR)])


def finish_voice(src, dst, clean_noise=True):
    """hum/noise/ess clean-up, then one measured gain to -14 LUFS and a limiter"""
    chain = "highpass=f=80," + ("afftdn=nr=10:nf=-45," if clean_noise else "") + "equalizer=f=250:t=q:w=1:g=-2,equalizer=f=3200:t=q:w=1.2:g=2,deesser=i=0.3"
    ff(["-v", "error", "-i", src, "-vn", "-ac", "1", "-ar", SR, "-af", chain, WORK / "_v.wav"])
    m = re.findall(r"I:\s+(-?[\d.]+) LUFS", ff(["-i", WORK / "_v.wav", "-af", "ebur128", "-f", "null", "-"], capture=True))
    gain = max(-20, min(24, -14 - float(m[-1]))) if m else 0
    ff(["-v", "error", "-i", WORK / "_v.wav", "-af", f"volume={gain:.2f}dB,alimiter=limit=0.89:level=false", "-ar", SR, dst])
    (WORK / "_v.wav").unlink()


def sound_graph(first, has_music, music_volume):
    """filter text that mixes [first]=voice, [first+1]=sfx, [first+2]=music (ducks under the voice) into [aout]"""
    end = "alimiter=limit=0.89:level=false[aout]"
    if not has_music: return f"[{first}:a][{first + 1}:a]amix=inputs=2:normalize=0:duration=first,{end}"
    return (f"[{first}:a]asplit[vo][key];[{first + 2}:a]aresample={SR},aformat=channel_layouts=mono,volume={music_volume}[m];"
            f"[m][key]sidechaincompress=threshold=0.03:ratio=6:attack=30:release=500[duck];"
            f"[vo][{first + 1}:a][duck]amix=inputs=3:normalize=0:duration=first,{end}")


def compose(base, voice, dur, out, ass=None, overlays=(), events=(), music_volume=0.12, copy=False, quick=False):
    """base picture + full-screen scenes + captions + voice + effects + music -> finished video"""
    fonts_here()
    finish_voice(voice, WORK / "voice.wav"); sfx_track(events, dur, WORK / "sfx.wav")
    music = [p for p in inside(INPUT, AUDIO_EXT) if p.stem.lower().startswith("music")]
    cmd, g, last = ["-v", "error", "-i", base], [], "[0:v]"
    for k, (f, s, d) in enumerate(overlays, 1):          # a scene slides up over the speaker, then cuts back
        cmd += ["-i", f]
        g.append(f"[{k}:v]setpts=PTS-STARTPTS+{s:.3f}/TB[s{k}];{last}[s{k}]overlay=x=0:y='if(lt(t-{s:.3f},0.25),H*pow(1-(t-{s:.3f})/0.25,3),0)':eof_action=pass:enable='between(t,{s:.3f},{s + d - 0.001:.3f})'[o{k}]")
        last = f"[o{k}]"
    n = len(overlays) + 1
    cmd += ["-i", WORK / "voice.wav", "-i", WORK / "sfx.wav"] + (["-stream_loop", "-1", "-i", music[0]] if music else [])
    g.append(last + (f"ass={ass.name}:fontsdir=fonts," if ass else "") + "format=yuv420p[vout]")
    g.append(sound_graph(n, bool(music), music_volume))
    if copy: g.pop(-2)                                    # picture is already final: only the sound is new
    ff(cmd + ["-filter_complex", ";".join(g), "-map", "0:v" if copy else "[vout]", "-map", "[aout]"] + (["-c:v", "copy"] if copy else
             ["-c:v", "libx264", "-preset", "ultrafast" if quick else "medium", "-crf", "28" if quick else "18"]) + ["-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", "-t", f"{dur:.3f}", out.resolve()], cwd=WORK)


# ------------------------------------------------------------------ plan / output
def load_plan():
    if not PLAN.exists(): stop("plan.json is missing. Run the prep step first.")
    t = PLAN.read_text(encoding="utf-8-sig").strip()
    t = re.sub(r"^```\w*\s*|\s*```$", "", t)            # pasted from a chat window
    try: return json.loads(t)
    except json.JSONDecodeError as e:
        stop(f"plan.json is not valid JSON - line {e.lineno}, column {e.colno}: {e.msg}\n  {(t.splitlines() + [''])[min(e.lineno - 1, len(t.splitlines()))].strip()[:120]}")


def save_plan(p):
    """one caption / scene per line, so people and AIs can read and edit it"""
    def flat(x): return json.dumps(x, ensure_ascii=False)
    def block(v, ind):
        if isinstance(v, list) and v and isinstance(v[0], dict): return "[\n" + ",\n".join(" " * (ind + 2) + (block(x, ind + 2) if any(isinstance(y, list) and y and isinstance(y[0], dict) and "text" in y[0] for y in x.values()) else flat(x)) for x in v) + "\n" + " " * ind + "]"
        if isinstance(v, dict) and any(isinstance(y, list) for y in v.values()): return "{\n" + ",\n".join(" " * (ind + 2) + flat(k) + ": " + block(y, ind + 2) for k, y in v.items()) + "\n" + " " * ind + "}"
        return flat(v)
    if PLAN.exists():
        n = 1
        while (WORK / f"plan_old_{n}.json").exists(): n += 1
        (WORK / f"plan_old_{n}.json").write_bytes(PLAN.read_bytes())
        print(f"(your earlier plan.json was kept as work/plan_old_{n}.json)")
    PLAN.write_text(block(p, 0) + "\n", encoding="utf-8")


def next_out(name, ext=".mp4"):
    name = re.sub(r'[<>:"/\\|?*]+', "-", name).strip(" .") or "video"; n = 1
    while (OUTPUT / f"{name}_v{n}{ext}").exists(): n += 1
    return OUTPUT / f"{name}_v{n}{ext}"


def sheet(video, dur, path, n=12):
    """contact sheet: n moments of the video in one picture"""
    rows = math.ceil(n / 6)
    ff(["-v", "error", "-i", video, "-vf", f"fps={n / dur:.6f},scale=270:-2,tile=6x{rows}:padding=6", "-frames:v", "1", "-q:v", "3", path])
    print(f"LOOK at this picture: {path.relative_to(ROOT)}")


def problems(errs, warns):
    for w in warns: print("CHECK: " + w)
    if errs: stop("plan.json needs fixing:\n" + "\n".join("  - " + e for e in errs))
    print("Plan is OK.")


def args(steps, extra=None):
    import argparse
    ap = argparse.ArgumentParser(prog="run", formatter_class=argparse.RawDescriptionHelpFormatter, description="Steps:\n" + "\n".join(f"  {k:9} {v}" for k, v in steps.items()))
    ap.add_argument("step", nargs="?", choices=list(steps))
    ap.add_argument("--lang", default="bn", help="spoken language: bn, en, hi ... or auto")
    ap.add_argument("--model", help="bangla (default for bn), large-v3-turbo (default for the rest), large-v3, small (fast)")
    for a, k in (extra or {}).items(): ap.add_argument(a, **k)
    r = ap.parse_args()
    if not r.step: ap.print_help(); sys.exit(0)
    r.model = r.model or ("bangla" if r.lang == "bn" else "large-v3-turbo")
    return r


def doctor(browser=True):
    import faster_whisper, av, imageio_ffmpeg  # noqa: F401  (fails here = setup is incomplete)
    if (ROOT / "tools" / "face.py").exists() and subprocess.run([sys.executable, str(ROOT / "tools" / "face.py")], capture_output=True).returncode: stop("OpenCV does not start; run setup again.")
    r = subprocess.run([ffmpeg(), "-hide_banner", "-filters"], capture_output=True, text=True, errors="replace").stdout
    if " ass " not in r: stop("this ffmpeg cannot burn captions; run setup again.")
    if browser:
        from playwright.sync_api import sync_playwright
        def works():
            with sync_playwright() as p:
                for ch in ("chrome", "msedge", None):
                    try: (p.chromium.launch(channel=ch) if ch else p.chromium.launch()).close(); return True
                    except Exception: pass
        if not works():
            print("No Chrome or Edge found; downloading a small browser for the animations ...", flush=True)
            subprocess.run([sys.executable, "-m", "playwright", "install", "chromium"], check=True)
            if not works(): stop("the browser does not start. Install Google Chrome, then run setup again.")
    print("Everything is installed. You can start.")
