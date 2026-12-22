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
ADMIN = f"http://localhost:8765/admin.html?{SIGQ}"
SHOTS = "dev/tests/shots"
PASS = "革命の部屋"
results = []
def check(name, cond, extra=""):
    results.append(bool(cond))
    print(("PASS " if cond else "FAIL ") + name + (("  " + str(extra)) if extra else ""))

HN = "document.getElementById('liveLikeN').textContent"
VN = "document.getElementById('likeN').textContent"
COIN = "document.getElementById('coinN').textContent"

def fs_call(method, path, token="owner", body=None):
    hd = {"Content-Type": "application/json"}
    if token: hd["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(f"{FS}/{path}", method=method, data=json.dumps(body).encode() if body else None, headers=hd)
    try: return json.load(urllib.request.urlopen(req))
    except urllib.error.HTTPError as e: return e.code

def panel(name): return f'.live:has(.nm:has-text("{name}"))'
def rowsel(name, who): return f'{panel(name)} .amr:has(.nm:text-is("{who}"))'

async def main():
    proc = ensure_signal_server(); eproc = ensure_emulators(); clear_emulators()
    async with async_playwright() as p:
        b = await p.chromium.launch(executable_path="/usr/bin/google-chrome", args=[
            "--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream", "--autoplay-policy=no-user-gesture-required"])
        errs = []

        async def start_host(hname):
            ctx = await b.new_context(viewport={"width": 390, "height": 844}, permissions=["camera", "microphone"])
            h = await ctx.new_page(); h.on("pageerror", lambda e: errs.append(f"{hname}: " + str(e)))
            h.on("dialog", lambda d: asyncio.ensure_future(d.accept()))
            await h.goto(URL); await h.wait_for_timeout(1500)
            if not await h.evaluate("document.body.classList.contains('edit')"):
                await h.evaluate("document.getElementById('gear').click()")
            await h.click("#liveBtn")
            await h.fill("#inLivePass", PASS); await h.fill("#inHostName", hname); await h.uncheck("#chkMic")
            await h.click("#liveStart")
            await wait_for(h, "document.getElementById('liveStatus').textContent === '配信中'")
            link = await h.input_value("#liveUrl")
            check(f"{hname}: no admin link in host settings", not await h.evaluate("!!document.getElementById('admUrl') || document.body.innerText.includes('管理ページ')"))
            await h.click("#doneBtn"); await h.wait_for_timeout(300)
            return h, link

        async def viewer(link, name):
            c = await b.new_context(viewport={"width": 390, "height": 844})
            v = await c.new_page(); v.on("pageerror", lambda e: errs.append(f"viewer {name}: " + str(e)))
            await v.goto(link); await v.wait_for_timeout(300)
            await v.evaluate(f"localStorage.setItem('hct-chatname-v1', '{name}')")
            await v.fill("#watchPass", PASS); await v.click("#camStartBtn")
            await wait_for(v, "document.body.classList.contains('synced') && !document.getElementById('chatBar').classList.contains('hidden')", 15000)
            await v.wait_for_timeout(500)
            return v

        h1, link1 = await start_host("Aさん")
        h2, link2 = await start_host("Bさん")
        await h1.wait_for_timeout(1500)

        # 登録：ログインなしで作れるが、読めるのは管理者だけ
        docs = fs_call("GET", "lives")
        names = sorted(d["fields"]["name"]["stringValue"] for d in docs.get("documents", [])) if isinstance(docs, dict) else docs
        check("both lives registered in Firestore", names == ["Aさん", "Bさん"], names)
        check("registry holds only the allowed fields", all(set(d["fields"]) == {"liveId", "key", "name", "startedAt"} for d in docs["documents"]))
        check("anonymous cannot read the registry", fs_call("GET", "lives", token=None) == 403, fs_call("GET", "lives", token=None))

        va = await viewer(link1, "たろう")
        vb = await viewer(link2, "はなこ")

        # 管理サイト：ログインだけでは入れない（admins に登録された人だけ）
        actx = await b.new_context(viewport={"width": 820, "height": 1180})
        adm = await actx.new_page(); adm.on("pageerror", lambda e: errs.append("admin: " + str(e)))
        adm.on("dialog", lambda d: asyncio.ensure_future(d.accept()))
        await adm.goto(ADMIN)
        check("logged out: login screen", await wait_for(adm, "!document.getElementById('loginBtn').disabled && !document.getElementById('vLogin').classList.contains('hidden')") and await adm.is_visible("#vLogin"))
        await adm.evaluate("__calTestLogin('u-op', 'op@example.com', 'Op')")
        check("not an admin yet: denied screen with id", await wait_for(adm, "!document.getElementById('vDenied').classList.contains('hidden')", 10000))
        uid = await adm.text_content("#deniedUid")
        check("denied screen shows the account id", uid == (await adm.evaluate("firebase.auth().currentUser.uid")) and len(uid) > 5, uid)
        tok = await adm.evaluate("firebase.auth().currentUser.getIdToken()")
        check("logged-in non-admin cannot read the registry", fs_call("GET", "lives", token=tok) == 403, fs_call("GET", "lives", token=tok))
        check("non-admin cannot delete a registry entry", fs_call("DELETE", "lives/" + docs["documents"][0]["name"].split("/")[-1], token=tok) == 403)
        fs_call("PATCH", f"admins/{uid}", body={"fields": {"on": {"booleanValue": True}}})   # コンソールで admins/{uid} を作ったのと同じ
        await adm.reload()
        check("after registering as admin: main screen", await wait_for(adm, "!document.getElementById('vMain').classList.contains('hidden')", 15000))
        check("two live panels", await wait_for(adm, "document.querySelectorAll('#lives .live').length === 2", 15000), await adm.evaluate("document.querySelectorAll('#lives .live').length"))
        check("both connected (live)", await wait_for(adm, "document.querySelectorAll('#lives .live.on').length === 2", 20000))
        await adm.evaluate("document.querySelectorAll('#lives .live').forEach(d => d.open = true)")
        await adm.locator(rowsel("Aさん", "たろう")).wait_for(timeout=10000); await adm.locator(rowsel("Bさん", "はなこ")).wait_for(timeout=10000)
        check("each panel lists its own viewer", True)
        check("panel A does not list B's viewer", await adm.locator(rowsel("Aさん", "はなこ")).count() == 0)

        # コイン（Aさんの配信の たろう にだけ届く）
        await adm.click(rowsel("Aさん", "たろう") + ' [data-c="100"]')
        check("coin +100 reaches the viewer of live A", await wait_for(va, COIN + " === '100'", 6000), await va.evaluate(COIN))
        check("viewer of live B unaffected", await vb.evaluate(COIN) == "")
        await adm.click(rowsel("Aさん", "たろう") + ' [data-c="-100"]')
        check("coin −100", await wait_for(va, COIN + " === ''", 6000))
        await adm.fill(rowsel("Aさん", "たろう") + " .cn", "300"); await adm.click(rowsel("Aさん", "たろう") + ' [data-cs="1"]')
        check("custom 300 coins", await wait_for(va, COIN + " === '300'", 6000), await va.evaluate(COIN))
        await adm.click(rowsel("Bさん", "はなこ") + ' [data-c="500"]')
        check("live B coin reaches its own viewer", await wait_for(vb, COIN + " === '500'", 6000))
        check("live A viewer still 300", await va.evaluate(COIN) == "300")

        # ギフトの値段（配信ごと）
        inp = f'{panel("Aさん")} .gc label:has-text("バラ") input'
        await adm.fill(inp, "7"); await adm.press(inp, "Enter"); await adm.evaluate("document.activeElement.blur()")
        await va.click("#giftOpen")
        check("gift price changed on live A", await wait_for(va, "document.querySelector('#giftGrid [data-g=rose] .c').textContent === '🪙7'", 6000))
        await va.click("#giftClose")
        await vb.click("#giftOpen")
        check("live B price unchanged", await vb.evaluate("document.querySelector('#giftGrid [data-g=rose] .c').textContent") == "🪙1")
        await vb.click("#giftClose")

        # 1タップのハート数
        await adm.select_option(rowsel("Aさん", "たろう") + " .ms", "10")
        await va.wait_for_timeout(500)
        await va.mouse.click(200, 420); await va.wait_for_timeout(100); await va.mouse.click(201, 421)
        check("viewer: tap gives 10", await wait_for(va, VN + " === '10'", 4000), await va.evaluate(VN))
        check("host A total 10", await wait_for(h1, HN + " === '10'", 6000), await h1.evaluate(HN))
        await adm.click(f'{panel("Bさん")} .def button[data-k="3"]')
        await vb.wait_for_timeout(600)
        await vb.mouse.click(200, 420); await vb.wait_for_timeout(100); await vb.mouse.click(201, 421)
        check("host B default 3 per tap", await wait_for(h2, HN + " === '3'", 6000), await h2.evaluate(HN))
        check("host A unaffected by B's setting", await h1.evaluate(HN) == "10")
        await va.wait_for_timeout(1500)
        check("viewer count stays 10", await va.evaluate(VN) == "10", await va.evaluate(VN))
        await adm.screenshot(path=f"{SHOTS}/am0-admin.png")

        # コメント禁止
        await adm.click(rowsel("Aさん", "たろう") + " [data-mute]")
        await va.evaluate("document.getElementById('chatName').value = 'たろう'")
        await va.fill("#chatText", "こんにちは"); await va.click("#chatSend")
        check("muted viewer sees a notice", await wait_for(va, "document.getElementById('toast').textContent.includes('コメントできません')", 5000))
        await adm.click(rowsel("Aさん", "たろう") + " [data-mute]")
        await va.wait_for_timeout(1800)
        await va.fill("#chatText", "ひさしぶり"); await va.click("#chatSend")
        check("unmuted comment reaches host", await wait_for(h1, "document.getElementById('chat').textContent.includes('ひさしぶり')", 6000))

        # 配信から外す（その配信だけ）
        await adm.click(rowsel("Aさん", "たろう") + " [data-ban]")
        check("kicked viewer sees notice", await wait_for(va, "document.getElementById('camMsg').textContent.includes('外されました')", 8000))
        await va.reload(); await va.wait_for_timeout(500)
        check("kicked viewer cannot rejoin", await wait_for(va, "document.getElementById('camMsg').textContent.includes('外されました')", 15000))
        check("live B viewer still watching", await vb.evaluate("document.body.classList.contains('synced')"))
        await adm.click(rowsel("Aさん", "たろう") + " [data-ban]")
        await va.reload(); await va.wait_for_timeout(500)
        check("after unban, rejoin works", await wait_for(va, "document.body.classList.contains('synced')", 20000))

        # 配信が終わると、管理サイトでも「配信中」から外れる
        await h2.evaluate("document.getElementById('gear').click()"); await h2.click("#liveBtn"); await h2.click("#liveStop")
        check("ended live leaves the on-air count", await wait_for(adm, "document.querySelectorAll('#lives .live.on').length === 1", 15000))

        # 管理者でない人はログインしても入れない
        xctx = await b.new_context(); x = await xctx.new_page(); await x.goto(ADMIN)
        await wait_for(x, "!document.getElementById('loginBtn').disabled")
        await x.evaluate("__calTestLogin('u-other', 'other@example.com', 'Other')")
        check("other account is denied", await wait_for(x, "!document.getElementById('vDenied').classList.contains('hidden')", 10000))
        check("denied page lists nothing", await x.evaluate("document.querySelectorAll('#lives .live').length") == 0)

        # Firestore の無料枠（読み取り1日5万件）：開きっぱなしでも使い切らないように、全部読むのは最初だけ。あとは新しいものだけを聞く
        now = time.time(); iso = lambda s: time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now - s))
        def mklive(i, ago): fs_call("PATCH", f"lives/lv-{i:016d}", body={"fields": {"liveId": {"stringValue": f"hct-{i:09d}"}, "key": {"stringValue": "k" * 24}, "name": {"stringValue": "old"}, "startedAt": {"timestampValue": iso(ago)}}})
        for i in range(30): mklive(i, 7200 + i * 60)
        reads = []
        async def count(r):
            if "runQuery" in r.url:
                try: reads.append((time.time(), sum(1 for x in await r.json() if "document" in x)))
                except Exception: pass
        adm.on("response", lambda r: asyncio.ensure_future(count(r)))
        await adm.reload(); await wait_for(adm, "document.querySelectorAll('#lives .live.on').length === 2", 40000)
        first = [n for _, n in reads[:2]]; t0 = time.time(); await adm.wait_for_timeout(26000)
        later = [n for t, n in reads if t > t0]
        check("admin: reads everything once, then only what is new", max(first) >= 30 and len(later) >= 2 and max(later) <= 3, (first, later))
        mklive(99, 0)
        check("admin: a live started later still appears", await wait_for(adm, "[...panelsText()].some(x => x.includes('00000'))".replace("[...panelsText()]", "[...document.querySelectorAll('.live .nm')].map(e => e.textContent)"), 20000))
        await adm.route("**/documents:runQuery", lambda r: r.fulfill(status=429, headers={"Access-Control-Allow-Origin": "*"}, body="{}"))
        check("admin: quota used up is explained", await wait_for(adm, "document.getElementById('toast').textContent.includes('無料枠を使い切った')", 20000))
        await adm.route("**/documents/admins/**", lambda r: r.fulfill(status=429, headers={"Access-Control-Allow-Origin": "*"}, body="{}")); await adm.reload()
        check("admin: quota used up at login is not shown as 'not an admin'", await wait_for(adm, "document.getElementById('loginMsg').textContent.includes('無料枠を使い切った') && document.getElementById('vDenied').classList.contains('hidden')", 15000))
        check("no page errors", not errs, errs)
        await b.close()
    if proc: proc.terminate()
    if eproc: eproc.terminate()
    print(f"{sum(results)}/{len(results)} passed")
    sys.exit(0 if all(results) else 1)

if __name__ == "__main__": asyncio.run(main())
