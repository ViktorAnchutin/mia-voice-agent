import base64, json, os, sys, urllib.request, urllib.error

SRC = "/Users/viktor/Dev/dating-onboarding-agent/avatar/mia.png"
MODEL = os.environ.get("MODEL", "gemini-3-pro-image")
prompt_file, out = sys.argv[1], sys.argv[2]
prompt = open(prompt_file).read()
img = base64.b64encode(open(SRC, "rb").read()).decode()
body = {
    "contents": [{"parts": [{"inline_data": {"mime_type": "image/png", "data": img}}, {"text": prompt}]}],
    "generationConfig": {"responseModalities": ["IMAGE"], "imageConfig": {"aspectRatio": "2:3"}},
}
req = urllib.request.Request(
    f"https://generativelanguage.googleapis.com/v1beta/models/{MODEL}:generateContent",
    data=json.dumps(body).encode(),
    headers={"Content-Type": "application/json", "x-goog-api-key": os.environ["GEMINI_API_KEY"]},
)
try:
    resp = json.load(urllib.request.urlopen(req, timeout=300))
except urllib.error.HTTPError as e:
    print("HTTP", e.code, e.read().decode()[:2000]); sys.exit(1)
for c in resp.get("candidates", []):
    for p in c.get("content", {}).get("parts", []):
        d = p.get("inlineData") or p.get("inline_data")
        if d:
            open(out, "wb").write(base64.b64decode(d["data"]))
            print("saved", out, d.get("mimeType")); sys.exit(0)
        if "text" in p:
            print("text:", p["text"][:500])
print("no image", json.dumps(resp)[:1500]); sys.exit(2)
