"""管理サイト（admin.html）：このサイトで行われているすべての配信を一覧にして、配信ごとに
視聴者のコイン・1タップのハート数・コメント禁止・退出、ギフトの値段を管理する。Firebase エミュレーター（ルールは dev/firebase/firestore.rules）を使う"""
import asyncio, json, os, subprocess, sys, time, urllib.request
from playwright.async_api import async_playwright
sys.path.insert(0, "dev/tests")
from test_live import ensure_signal_server, wait_for
FS = "http://127.0.0.1:8080/v1/projects/demo-hct/databases/(default)/documents"

def up(url):
    try: urllib.request.urlopen(url, timeout=2); return True
    except urllib.error.HTTPError: return True
    except Exception: return False

def ensure_emulators():                                 # test_calendar.py と同じ（エミュレーターが動いていなければ起動する）
    if up("http://127.0.0.1:9099/") and up("http://127.0.0.1:8080/"): return None
    cfg = os.path.join(os.path.dirname(__file__), "..", "firebase", "firebase.json")
    proc = subprocess.Popen(["npx", "--yes", "firebase-tools@14", "emulators:start", "--only", "auth,firestore",
                             "--project", "demo-hct", "--config", cfg], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for _ in range(180):
        if up("http://127.0.0.1:9099/") and up("http://127.0.0.1:8080/"): return proc
        time.sleep(1)
    raise SystemExit("Firebase エミュレーターを起動できませんでした")

def clear_emulators():
    for url in ["http://127.0.0.1:8080/emulator/v1/projects/demo-hct/databases/(default)/documents",
                "http://127.0.0.1:9099/emulator/v1/projects/demo-hct/accounts"]:
        urllib.request.urlopen(urllib.request.Request(url, method="DELETE"))

SIGQ = "sig=127.0.0.1:9000&fb=emu"
URL = f"http://localhost:8765/index.html?{SIGQ}"
ADMIN = f"http://localhost:8765/admin.html?{SIGQ}&all=1"
PASS = "革命の部屋"
LINK = "https://pay.paypay.ne.jp/ABCDEF123456"
results = []
def check(name, cond, extra=""):
    results.append(bool(cond))
    print(("PASS " if cond else "FAIL ") + name + (("  " + str(extra)) if extra else ""))

def fs_call(method, path, token="owner", body=None):
    hd = {"Content-Type": "application/json"}
    if token: hd["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(f"{FS}/{path}", method=method, data=json.dumps(body).encode() if body else None, headers=hd)
    try: return json.load(urllib.request.urlopen(req))
    except urllib.error.HTTPError as e: return e.code

async def main():
    proc = ensure_signal_server(); eproc = ensure_emulators(); clear_emulators()
    async with async_playwright() as p:
        b = await p.chromium.launch(executable_path="/usr/bin/google-chrome", args=[
            "--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream"])
        errs = []
        actx = await b.new_context(viewport={"width": 820, "height": 1180})
        adm = await actx.new_page(); adm.on("pageerror", lambda e: errs.append("admin: " + str(e)))
        adm.on("dialog", lambda d: asyncio.ensure_future(d.accept()))
        await adm.goto(ADMIN)
        await wait_for(adm, "!document.getElementById('loginBtn').disabled")
        await adm.evaluate("__calTestLogin('u-op', 'op@example.com', 'Op')")
        await wait_for(adm, "!document.getElementById('vDenied').classList.contains('hidden')", 10000)
        uid = await adm.text_content("#deniedUid")
        tok = await adm.evaluate("firebase.auth().currentUser.getIdToken()")
        body = {"fields": {"servers": {"stringValue": "[]"}}}
        check("anonymous cannot write config/ice", fs_call("PATCH", "config/ice", token=None, body=body) == 403)
        check("non-admin cannot write config/ice", fs_call("PATCH", "config/ice", token=tok, body=body) == 403)
        fs_call("PATCH", f"admins/{uid}", body={"fields": {"on": {"booleanValue": True}}})
        await adm.reload()
        await wait_for(adm, "!document.getElementById('vMain').classList.contains('hidden')", 15000)
        await adm.click("#iceBox summary")
        await adm.fill("#iceUrls", "bad"); await adm.click("#iceSave")
        check("bad url refused", fs_call("GET", "config/ice", token=None) == 404)
        await adm.fill("#iceUrls", "turn:turn.example.test:80,turns:turn.example.test:443?transport=tcp"); await adm.fill("#iceUser", "usr"); await adm.fill("#icePass", "pw")
        await adm.click("#iceSave"); await adm.wait_for_timeout(1000)
        doc = fs_call("GET", "config/ice", token=None)
        check("anyone can read config/ice", isinstance(doc, dict))
        servers = json.loads(doc["fields"]["servers"]["stringValue"]) if isinstance(doc, dict) else []
        check("saved server details", servers and servers[0]["username"] == "usr" and len(servers[0]["urls"]) == 2, servers)

        # 配信のページが読み込んで端末に覚える
        hctx = await b.new_context(viewport={"width": 390, "height": 844})
        h = await hctx.new_page(); h.on("pageerror", lambda e: errs.append("host: " + str(e)))
        await h.goto(URL)
        check("host page picks up the server", await wait_for(h, "(JSON.parse(localStorage.getItem('hct-ice-v1')||'[]')[0]||{}).username === 'usr'", 8000))
        # 標準に戻す
        await adm.click("#iceOff"); await adm.wait_for_timeout(1000)
        check("reset deletes the config", fs_call("GET", "config/ice", token=None) == 404)
        await h.reload()
        check("host page forgets it", await wait_for(h, "localStorage.getItem('hct-ice-v1') === null", 8000))
        check("no page errors", not errs, errs)
        await b.close()
    proc and proc.terminate(); eproc and eproc.terminate()
    ok = all(results); print(f"{sum(results)}/{len(results)} passed"); sys.exit(0 if ok else 1)

asyncio.run(main())
