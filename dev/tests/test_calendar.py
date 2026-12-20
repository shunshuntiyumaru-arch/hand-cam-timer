"""配信予定（Firebase）：Firebase エミュレーター（Auth と Firestore、ルールは dev/firebase/firestore.rules）で確かめる。
エミュレーターが動いていなければ起動する（firebase-tools 14 と Java 21 以上が要る）。
Google のログイン画面はこの環境では開けないので、エミュレーターの「Google でログインした扱い」を使う。"""
import asyncio, datetime, json, os, subprocess, sys, time, urllib.request
from playwright.async_api import async_playwright

URL = "http://localhost:8765/index.html?fb=emu"
SHOTS = "dev/tests/shots"
PASS = "革命の部屋"
FS = "http://127.0.0.1:8080/v1/projects/demo-hct/databases/(default)/documents"
results = []
def check(name, cond, extra=""):
    results.append(bool(cond))
    print(("PASS " if cond else "FAIL ") + name + (("  " + str(extra)) if extra else ""))

def up(url):
    try: urllib.request.urlopen(url, timeout=2); return True
    except urllib.error.HTTPError: return True
    except Exception: return False

def ensure_emulators():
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

def fs_get(path, token=None):
    req = urllib.request.Request(f"{FS}/{path}", headers={"Authorization": f"Bearer {token}"} if token else {})
    try: return json.load(urllib.request.urlopen(req))
    except urllib.error.HTTPError as e: return e.code

async def wait_for(pg, expr, timeout=15000):
    try: await pg.wait_for_function(expr, timeout=timeout); return True
    except Exception: return False

async def main():
    proc = ensure_emulators(); clear_emulators()
    tomorrow = (datetime.date.today() + datetime.timedelta(days=1)).isoformat()
    later = (datetime.date.today() + datetime.timedelta(days=3)).isoformat()
    async with async_playwright() as p:
        b = await p.chromium.launch(executable_path="/usr/bin/google-chrome", args=[
            "--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream"])
        mk = lambda: b.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2, is_mobile=True,
                                   has_touch=True, permissions=["camera", "microphone"])
        errs = []
        hctx = await mk(); host = await hctx.new_page()
        host.on("pageerror", lambda e: errs.append("host: " + str(e)))
        host.on("dialog", lambda d: asyncio.ensure_future(d.accept()))
        await host.goto(URL); await host.wait_for_timeout(1200)
        if not await host.evaluate("document.body.classList.contains('edit')"):
            await host.evaluate("document.getElementById('gear').click()")
        await host.click("#liveBtn")
        link = await host.input_value("#liveUrl")
        check("watch link shown before going live", "#watch=hct-" in link, link)
        ok = await wait_for(host, "!document.getElementById('calLogin').disabled")
        check("login ready", ok)
        check("logged out at first", await host.is_visible("#calLogin") and not await host.is_visible("#calIn"))

        # ログイン（エミュレーター）
        await host.evaluate("__calTestLogin('u-alice', 'alice@example.com', 'Alice')")
        ok = await wait_for(host, "!document.getElementById('calIn').classList.contains('hidden')")
        check("logged in", ok, await host.text_content("#calUser"))
        await wait_for(host, "!document.getElementById('calSave').disabled")
        check("empty list message", "まだ予定はありません" in await host.text_content("#calList"))

        # パスワードがないと保存できない
        await host.fill("#calDate", tomorrow); await host.fill("#calTime", "20:00"); await host.fill("#calTitle", "数学")
        await host.click("#calSave"); await host.wait_for_timeout(300)
        check("needs password first", "視聴パスワード" in await host.text_content("#calMsg"))
        await host.fill("#inLivePass", PASS); await host.wait_for_timeout(1800)

        # 追加
        await host.fill("#calN", "20"); await host.fill("#calMemo", "過去問")
        await host.click("#calSave")
        ok = await wait_for(host, "document.querySelectorAll('#calList .calitem').length === 1")
        check("event added", ok, await host.text_content("#calMsg"))
        await host.fill("#calDate", later); await host.fill("#calTime", "19:30"); await host.fill("#calTitle", "英語")
        await host.click("#calSave")
        ok = await wait_for(host, "document.querySelectorAll('#calList .calitem').length === 2")
        check("second event added", ok)
        whens = await host.evaluate("[...document.querySelectorAll('#calList .when')].map(e => e.textContent)")
        check("sorted by date", "20:00" in whens[0] and "19:30" in whens[1], whens)
        check("form cleared", await host.input_value("#calTitle") == "")

        # 変更
        await host.click("#calList .calitem:nth-child(2) [data-a=edit]")
        check("edit fills form", await host.input_value("#calTitle") == "英語")
        await host.fill("#calTitle", "英語 長文"); await host.click("#calSave")
        ok = await wait_for(host, "[...document.querySelectorAll('#calList .what')].some(e => e.textContent === '英語 長文')")
        check("event edited", ok)
        await host.screenshot(path=f"{SHOTS}/c0-host-calendar.png", full_page=True)

        # 視聴者：配信していないときでも、パスワードを入れれば予定が見える
        vctx = await b.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2, is_mobile=True, has_touch=True)
        v = await vctx.new_page(); v.on("pageerror", lambda e: errs.append("viewer: " + str(e)))
        await v.goto(link); await v.wait_for_timeout(600)
        check("viewer: no schedule before password", not await v.is_visible("#schedBox"))
        await v.fill("#watchPass", PASS); await v.click("#camStartBtn")
        ok = await wait_for(v, "!document.getElementById('schedBox').classList.contains('hidden')", 10000)
        check("viewer: schedule shown while offline", ok)
        items = await v.evaluate("[...document.querySelectorAll('#schedList li')].map(li => li.innerText.replace(/\\n/g, ' '))")
        check("viewer: both events, next first", len(items) == 2 and "数学 20問" in items[0] and "過去問" in items[0] and "英語 長文" in items[1], items)
        await v.screenshot(path=f"{SHOTS}/c1-viewer-schedule.png")

        # 視聴者：パスワードが違えば予定は探せない
        v2ctx = await b.new_context(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True)
        v2 = await v2ctx.new_page(); await v2.goto(link); await v2.wait_for_timeout(600)
        await v2.fill("#watchPass", "ちがう"); await v2.click("#camStartBtn"); await v2.wait_for_timeout(2500)
        txt = await v2.evaluate("document.getElementById('schedBox').classList.contains('hidden') ? '' : document.getElementById('schedList').innerText")
        check("wrong password: no schedule", "数学" not in txt, txt)
        await v2ctx.close()

        # ルール：ほかの人は書き換えられない／一覧も取れない
        bob = await host.evaluate("""async () => {
            const r = await fetch('http://127.0.0.1:9099/identitytoolkit.googleapis.com/v1/accounts:signUp?key=x', {method:'POST',
              headers:{'Content-Type':'application/json'}, body: JSON.stringify({email:'bob@example.com', password:'bobbob', returnSecureToken:true})});
            return (await r.json()).idToken; }""")
        own = await host.evaluate("""async () => {
            const t = await firebase.auth().currentUser.getIdToken();
            const r = await fetch('http://127.0.0.1:8080/v1/projects/demo-hct/databases/(default)/documents/owners/' + firebase.auth().currentUser.uid,
              {headers:{Authorization:'Bearer ' + t}}); return (await r.json()).fields; }""")
        cal_id = own["calId"]["stringValue"]
        req = urllib.request.Request(f"{FS}/calendars/{cal_id}", method="PATCH", headers={"Authorization": f"Bearer {bob}", "Content-Type": "application/json"},
                                     data=json.dumps({"fields": {"owner": {"stringValue": "bob"}, "events": {"arrayValue": {}}}}).encode())
        try: urllib.request.urlopen(req); code = 200
        except urllib.error.HTTPError as e: code = e.code
        check("rules: others cannot overwrite", code == 403, code)
        check("rules: cannot list calendars", fs_get("calendars") == 403)
        check("rules: owner doc is private", fs_get(f"owners/u-alice", bob) == 403)

        # パスワードを変えると、予定も新しいパスワードで見られる場所へ移る
        await host.fill("#inLivePass", "新しい部屋")
        ok = await wait_for(host, "document.getElementById('calMsg').textContent.includes('新しいパスワード')", 10000)
        check("calendar moved on password change", ok)
        check("old place deleted", fs_get(f"calendars/{cal_id}") == 404)
        await v.reload(); await v.wait_for_timeout(600)
        await v.fill("#watchPass", "新しい部屋"); await v.click("#camStartBtn")
        ok = await wait_for(v, "document.getElementById('schedList').innerText.includes('数学')", 10000)
        check("viewer: new password shows schedule", ok)

        # 削除
        await host.click("#calList .calitem:nth-child(2) [data-a=del]")
        ok = await wait_for(host, "document.querySelectorAll('#calList .calitem').length === 1")
        check("event deleted", ok)

        # 別のスマホでログインすると、視聴用リンクとパスワードと予定を引き継げる
        h2ctx = await mk(); h2 = await h2ctx.new_page()
        h2.on("pageerror", lambda e: errs.append("host2: " + str(e)))
        h2.on("dialog", lambda d: asyncio.ensure_future(d.accept()))
        await h2.goto(URL); await h2.wait_for_timeout(1200)
        if not await h2.evaluate("document.body.classList.contains('edit')"):
            await h2.evaluate("document.getElementById('gear').click()")
        await h2.click("#liveBtn")
        check("new phone: different link at first", await h2.input_value("#liveUrl") != link)
        await wait_for(h2, "!document.getElementById('calLogin').disabled")
        await h2.evaluate("__calTestLogin('u-alice', 'alice@example.com', 'Alice')")
        ok = await wait_for(h2, "document.querySelectorAll('#calList .calitem').length === 1")
        check("new phone: schedule loaded", ok)
        check("new phone: same link taken over", await h2.input_value("#liveUrl") == link)
        check("new phone: password taken over", await h2.input_value("#inLivePass") == "新しい部屋")

        # ログアウト
        await host.click("#calLogout")
        ok = await wait_for(host, "!document.getElementById('calOut').classList.contains('hidden')")
        check("logged out", ok)

        check("no page errors", not errs, errs)
        await b.close()
    if proc: proc.terminate()
    print(f"{sum(results)}/{len(results)} passed")
    sys.exit(0 if all(results) else 1)

asyncio.run(main())
