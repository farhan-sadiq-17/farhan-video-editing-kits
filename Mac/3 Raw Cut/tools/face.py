"""Finds the speaker's face in some pictures (runs as its own process). Prints x, y, w, h as 0-1 per picture."""
import json, sys
import cv2, numpy as np

# read as text, because OpenCV cannot open files under a Windows user name with non-English letters
xml = open(cv2.data.haarcascades + "haarcascade_frontalface_default.xml", encoding="utf-8").read()
det = cv2.CascadeClassifier()
fs = cv2.FileStorage(xml, cv2.FILE_STORAGE_READ | cv2.FILE_STORAGE_MEMORY)
if not det.read(fs.getFirstTopLevelNode()): sys.exit("face model not loaded")
found = []
for f in sys.argv[1:]:
    g = cv2.imdecode(np.fromfile(f, "uint8"), 0)
    if g is None: continue
    H, W = g.shape
    r = det.detectMultiScale(cv2.equalizeHist(g), 1.1, 6, minSize=(W // 14, W // 14))
    if len(r): x, y, w, h = map(float, max(r, key=lambda b: b[2] * b[3])); found.append((x / W + w / W / 2, y / H + h / H / 2, w / W, h / H))
print(json.dumps(found))
