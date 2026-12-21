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

SIGQ = "room=1&sig=127.0.0.1:9000&fb=emu"
URL = f"http://localhost:8765/index.html?{SIGQ}"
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
            "--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream", "--autoplay-policy=no-user-gesture-required"])
        errs = []
        async def host(name, pw, room):
            c = await b.new_context(viewport={"width": 390, "height": 844}, permissions=["camera", "microphone"])
            h = await c.new_page(); h.on("pageerror", lambda e: errs.append(f"{name}: " + str(e)))
            await h.goto(URL); await h.wait_for_timeout(1500)
            if not await h.evaluate("document.body.classList.contains('edit')"):
                await h.evaluate("document.getElementById('gear').click()")
            await h.click("#liveBtn"); await h.fill("#inLivePass", pw); await h.fill("#inHostName", name); await h.uncheck("#chkMic")
            await h.evaluate("document.querySelectorAll('details.postbox').forEach(d => d.open = true)")
            if room:
                await h.check("#roomOn"); await h.fill("#roomPass", room); await h.click("#roomSave")
            await h.click("#liveStart")
            await wait_for(h, "document.getElementById('liveStatus').textContent === '配信中'")
            lid = (await h.input_value("#liveUrl")).split("watch=")[1]
            await h.click("#doneBtn")
            return h, lid
        a, ida = await host("Aさん", "ぱすA", "ひみつの部屋")
        bb, idb = await host("Bさん", "ぱすB", "ひみつの部屋")
        cc, idc = await host("Cさん", "ぱすC", "べつの部屋")
        d, idd = await host("Dさん", "ぱすD", "")

        rid_docs = lambda: fs_call("GET", "rooms", token=None)
        check("anonymous cannot list all rooms", rid_docs() in (403, 404), rid_docs())
        tiles = "document.querySelectorAll('#roomTiles .rtile').length"
        check("A gets one tile (B) automatically", await wait_for(a, tiles + " === 1", 30000), await a.evaluate(tiles))
        check("B gets one tile (A) automatically", await wait_for(bb, tiles + " === 1", 30000), await bb.evaluate(tiles))
        check("different room: C sees nobody", await cc.evaluate(tiles) == 0)
        check("no room: D sees nobody", await d.evaluate(tiles) == 0)
        fa = [f for f in a.frames if "tile=1" in f.url]
        check("A's tile shows B's stream (no live password needed)", fa and await wait_for(fa[0], "document.body.classList.contains('synced')", 25000))
        check("A's tile points at B", fa and idb in fa[0].url)
        fb = [f for f in bb.frames if "tile=1" in f.url]
        check("B's tile shows A's stream", fb and await wait_for(fb[0], "document.body.classList.contains('synced')", 25000))

        # 部屋の札がなければ入れない（ふつうの視聴者が room: で入ろうとしても通らない）
        vc = await b.new_context(viewport={"width": 390, "height": 844})
        v = await vc.new_page(); await v.goto(URL.replace("index.html?", "index.html?") + "#watch=" + idb); await v.wait_for_timeout(500)
        await v.fill("#watchPass", "room:0000"); await v.click("#camStartBtn")
        check("wrong room token is refused", await wait_for(v, "document.getElementById('camMsgText').textContent.includes('違')", 12000), await v.evaluate("document.getElementById('camMsgText').textContent"))

        # 抜けると部屋から消える（登録されている → 止めると消える）
        import hashlib, unicodedata
        rid = "room-" + hashlib.sha256(("room\n" + unicodedata.normalize("NFKC", "ひみつの部屋")).encode()).hexdigest()[:40]
        check("B is registered in the room", isinstance(fs_call("GET", f"rooms/{rid}/members/{idb}", token=None), dict))
        bb.on("dialog", lambda dlg: asyncio.ensure_future(dlg.accept()))
        await bb.evaluate("document.getElementById('gear').click()"); await bb.wait_for_timeout(300)
        if not await bb.is_visible("#liveStop"): await bb.click("#liveBtn")
        await bb.click("#liveStop"); await bb.wait_for_timeout(1500)
        check("B removed from the room after stopping", fs_call("GET", f"rooms/{rid}/members/{idb}", token=None) == 404)
        check("no page errors", not errs, errs)
        await b.close()
    proc and proc.terminate(); eproc and eproc.terminate()
    ok = all(results); print(f"{sum(results)}/{len(results)} passed"); sys.exit(0 if ok else 1)

asyncio.run(main())
