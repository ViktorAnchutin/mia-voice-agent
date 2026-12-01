import base64, json, os, sys, urllib.request, urllib.error

SRC = "/Users/viktor/Dev/dating-onboarding-agent/avatar/mia.png"
OUT_DIR = os.path.dirname(os.path.abspath(__file__))
MODEL = sys.argv[3] if len(sys.argv) > 3 else "gemini-3-pro-image"

prompt = open(sys.argv[1]).read()
n = sys.argv[2]

body = {
    "contents": [{"role": "user", "parts": [
        {"inline_data": {"mime_type": "image/png", "data": base64.b64encode(open(SRC, "rb").read()).decode()}},
        {"text": prompt},
    ]}],
    "generationConfig": {"responseModalities": ["IMAGE"], "imageConfig": {"aspectRatio": "2:3"}},
}
url = f"https://generativelanguage.googleapis.com/v1beta/models/{MODEL}:generateContent"
req = urllib.request.Request(url, data=json.dumps(body).encode(), headers={
    "Content-Type": "application/json", "x-goog-api-key": os.environ["GEMINI_API_KEY"]})
try:
    resp = json.load(urllib.request.urlopen(req, timeout=300))
except urllib.error.HTTPError as e:
    print("HTTP", e.code, e.read().decode()[:2000]); sys.exit(1)

for c in resp.get("candidates", []):
    for p in c.get("content", {}).get("parts", []):
        d = p.get("inline_data") or p.get("inlineData")
        if d:
            raw = os.path.join(OUT_DIR, f"open-palm-explain-{n}-raw.bin")
            open(raw, "wb").write(base64.b64decode(d["data"]))
            print("OK", d.get("mime_type") or d.get("mimeType"), raw); sys.exit(0)
        if "text" in p: print("TEXT", p["text"][:500])
print("NO IMAGE", json.dumps(resp)[:1500]); sys.exit(2)
