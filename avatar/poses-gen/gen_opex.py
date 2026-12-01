import base64, json, os, sys, urllib.request, urllib.error

prompt_file, out = sys.argv[1], sys.argv[2]
prompt = open(prompt_file).read()
src = "/Users/viktor/Dev/dating-onboarding-agent/avatar/mia.png"
img = base64.b64encode(open(src, "rb").read()).decode()
body = {
    "contents": [{"parts": [
        {"inline_data": {"mime_type": "image/png", "data": img}},
        {"text": prompt},
    ]}],
    "generationConfig": {"responseModalities": ["IMAGE"], "imageConfig": {"aspectRatio": "2:3"}},
}
model = os.environ.get("MODEL", "gemini-3-pro-image")
req = urllib.request.Request(
    f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
    data=json.dumps(body).encode(),
    headers={"Content-Type": "application/json", "x-goog-api-key": os.environ["GEMINI_API_KEY"]},
)
try:
    resp = json.load(urllib.request.urlopen(req, timeout=300))
except urllib.error.HTTPError as e:
    print("HTTP", e.code, e.read().decode()[:2000]); sys.exit(1)
for c in resp.get("candidates", []):
    for p in c.get("content", {}).get("parts", []):
        d = p.get("inline_data") or p.get("inlineData")
        if d:
            open(out, "wb").write(base64.b64decode(d["data"]))
            print("saved", out, d.get("mime_type") or d.get("mimeType")); sys.exit(0)
print("no image:", json.dumps(resp)[:2000]); sys.exit(2)
