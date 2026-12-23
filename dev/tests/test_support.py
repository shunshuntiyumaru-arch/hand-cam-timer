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
LINK = "https://pay.paypay.ne.jp/QwErTy987654"   # 管理サイトが消すテスト用の偽リンク（TEST_LINKS）とは別のもの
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
        ctx = await b.new_context(viewport={"width": 390, "height": 844}, permissions=["camera", "microphone"])
        h = await ctx.new_page(); h.on("pageerror", lambda e: errs.append("host: " + str(e)))
        mails = []
        async def mail(route):
            from urllib.parse import urlparse, parse_qs, unquote
            u = urlparse(route.request.url); qs = parse_qs(u.query); u = u._replace(path=u.path.replace("/publish", ""))
            mails.append({"topic": unquote(u.path.strip("/")), "title": qs.get("title", [""])[0], "message": qs.get("message", [""])[0], "click": qs.get("click", [""])[0]}); await route.fulfill(status=200, body="OK")
        await ctx.route("https://ntfy.sh/**", mail)
        tgs = []
        async def tg(route):
            from urllib.parse import urlparse, parse_qs
            u = urlparse(route.request.url); qs = parse_qs(u.query); meth = u.path.rsplit("/", 1)[-1]
            hd = {"Access-Control-Allow-Origin": "*", "Content-Type": "application/json"}
            if meth == "getUpdates": body = {"ok": True, "result": [{"update_id": 1, "message": {"chat": {"id": 4242, "first_name": "me"}, "text": "/start"}}]}
            elif meth == "sendMessage": tgs.append({"chat": qs.get("chat_id", [""])[0], "text": qs.get("text", [""])[0], "url": route.request.url}); body = {"ok": True, "result": {}}
            else: body = {"ok": False, "description": "unknown"}
            await route.fulfill(status=200, headers=hd, body=json.dumps(body))
        await ctx.route("https://api.telegram.org/**", tg)
        await h.goto(URL); await h.wait_for_timeout(1500)
        if not await h.evaluate("document.body.classList.contains('edit')"):
            await h.evaluate("document.getElementById('gear').click()")
        await h.click("#liveBtn")
        await h.fill("#inLivePass", PASS); await h.fill("#inHostName", "Aさん"); await h.uncheck("#chkMic")
        await h.click("#liveStart")
        await wait_for(h, "document.getElementById('liveStatus').textContent === '配信中'")
        link = await h.input_value("#liveUrl")

        vc = await b.new_context(viewport={"width": 390, "height": 844})
        v = await vc.new_page(); v.on("pageerror", lambda e: errs.append("viewer: " + str(e)))
        await v.goto(link); await v.wait_for_timeout(300)
        await v.evaluate("localStorage.setItem('hct-chatname-v1', 'たろう')")
        await v.fill("#watchPass", PASS); await v.click("#camStartBtn")
        await wait_for(v, "!document.getElementById('chatBar').classList.contains('hidden')", 15000)
        actx = await b.new_context(viewport={"width": 820, "height": 1180})
        adm = await actx.new_page(); await actx.route("https://ntfy.sh/**", mail); await actx.route("https://api.telegram.org/**", tg); adm.on("pageerror", lambda e: errs.append("admin: " + str(e)))
        adm.on("dialog", lambda d: asyncio.ensure_future(d.accept()))
        await adm.goto(ADMIN)
        await wait_for(adm, "!document.getElementById('loginBtn').disabled")
        await adm.evaluate("__calTestLogin('u-op', 'op@example.com', 'Op')")
        await wait_for(adm, "!document.getElementById('vDenied').classList.contains('hidden')", 10000)
        uid = await adm.text_content("#deniedUid")
        tok = await adm.evaluate("firebase.auth().currentUser.getIdToken()")
        check("non-admin cannot read supports", fs_call("GET", "supports", token=tok) == 403)
        fs_call("PATCH", f"admins/{uid}", body={"fields": {"on": {"booleanValue": True}}})
        await adm.reload()
        await adm.wait_for_function("document.querySelectorAll('#lives .live.on').length === 1", timeout=25000)
        await adm.click("#pushBox summary"); await adm.click("#pushGen")
        topic = await adm.input_value("#pushTopic")
        check("admin: random topic generated", topic.startswith("hct-") and len(topic) == 28, topic)
        await adm.fill("#pushTopic", "bad"); await adm.click("#pushSave")
        check("admin: short topic refused", not json.loads(await h.evaluate("localStorage.getItem('hct-push-v1')") or "{}").get("topic"))
        await adm.fill("#pushTopic", topic); await adm.click("#pushSave")
        check("host receives the topic from admin", await wait_for(h, f"(JSON.parse(localStorage.getItem('hct-push-v1')||'{{}}')).topic === '{topic}'", 6000))
        await adm.click("#pushTest"); await adm.wait_for_timeout(800)
        check("admin test push goes to ntfy", len(mails) == 1 and mails[0]["topic"] == topic, mails)
        mails.clear()
        TOK = "123456789:" + "A" * 35
        await adm.click("#tgBox summary"); await adm.fill("#tgToken", "bad"); await adm.click("#tgSave")
        check("telegram: bad token refused", not json.loads(await h.evaluate("localStorage.getItem('hct-push-v1')") or "{}").get("tg"))
        await adm.fill("#tgToken", TOK); await adm.click("#tgFind")
        check("telegram: chat id found automatically", await wait_for(adm, "document.getElementById('tgChat').value === '4242'", 4000))
        await adm.click("#tgSave")
        check("host receives the telegram settings", await wait_for(h, f"(JSON.parse(localStorage.getItem('hct-push-v1')||'{{}}')).tg && JSON.parse(localStorage.getItem('hct-push-v1')).tg.chat === '4242'", 6000))
        await adm.click("#tgTest"); await adm.wait_for_timeout(800)
        check("telegram test goes to the bot", len(tgs) == 1 and tgs[0]["chat"] == "4242" and "テスト" in tgs[0]["text"], tgs)
        check("admin shows the result", "送りました" in await adm.text_content("#tgState"))
        tgs.clear()
        check("host settings no longer have push UI", not await h.evaluate("!!document.getElementById('pushTopic')"))
        await v.wait_for_timeout(1700)
        await v.click("#scOpen"); await v.fill("#scName", "たろう"); await v.fill("#scAmount", "500"); await v.fill("#scText", "応援してる"); await v.fill("#scLink", LINK)
        await v.click("#scSend")
        await wait_for(h, "(JSON.parse(localStorage.getItem('hct-sc-v1')||'[]')).length === 1", 8000)
        await h.wait_for_timeout(1500)

        rec = json.loads(await h.evaluate("localStorage.getItem('hct-sc-v1')"))[0]
        check("host keeps no link locally", "link" not in rec and LINK not in await h.evaluate("localStorage.getItem('hct-sc-v1')"))
        check("host list shows no open-link button", await h.evaluate("!document.querySelector('#scList a')"))
        check("telegram push has name and amount but NOT the link", len(tgs) == 1 and "たろう" in tgs[0]["text"] and "500" in tgs[0]["text"] and "paypay" not in tgs[0]["text"].lower(), tgs)
        check("push has name and amount but NOT the link", len(mails) == 1 and "たろう" in mails[0]["message"] and "500" in mails[0]["message"] and "paypay" not in json.dumps(mails[0]), mails)

        check("anonymous cannot read supports", fs_call("GET", "supports", token=None) == 403)
        bad = {"fields": {"id": {"stringValue": "abcdef1"}, "liveId": {"stringValue": "x"}, "host": {"stringValue": "h"}, "name": {"stringValue": "n"},
               "amount": {"integerValue": "5"}, "text": {"stringValue": ""}, "link": {"stringValue": "https://evil.example.com/x"}, "at": {"timestampValue": "2026-12-21T00:00:00Z"}}}
        check("rules reject a non-PayPay link", fs_call("PATCH", "supports/abcdef1", token=None, body=bad) == 403)
        bad["fields"]["link"] = {"stringValue": "https://pay.paypay.ne.jp.evil.com/x"}
        check("rules reject look-alike host", fs_call("PATCH", "supports/abcdef1", token=None, body=bad) == 403)

        check("admin sees the support card", await wait_for(adm, "document.querySelectorAll('#supList .sup').length === 1", 15000))
        txt = await adm.text_content("#supList")
        check("card shows name, amount, message", "たろう" in txt and "500" in txt and "応援してる" in txt, txt)
        check("card has the PayPay link", await adm.evaluate("document.querySelector('#supList .sup a').href") == LINK)

        # 2件目：管理ページを開いたまま届く → 新着として光る
        await v.click("#scOpen"); await v.wait_for_timeout(1600); await v.fill("#scName", "たろう"); await v.fill("#scAmount", "1000"); await v.fill("#scText", ""); await v.fill("#scLink", LINK); await v.click("#scSend")
        check("new support appears while open (flagged new)", await wait_for(adm, "document.querySelectorAll('#supList .sup').length === 2 && !!document.querySelector('#supList .sup.new')", 20000))
        await adm.wait_for_function("document.querySelectorAll('#lives .live.on').length === 1", timeout=20000)
        await adm.click("#supList .sup .got")
        check("admin marks received: viewer gets the coins", await wait_for(v, "document.getElementById('coinN').textContent === '1000'", 8000), await v.evaluate("document.getElementById('coinN').textContent"))
        check("host list marks it received", await wait_for(h, "[...document.querySelectorAll('#scList .scitem')].some(r => r.classList.contains('got'))", 5000))
        await adm.wait_for_timeout(800)
        check("done button removes it", await adm.evaluate("document.querySelectorAll('#supList .sup').length") == 1 and len(fs_call("GET", "supports", token=tok).get("documents", [])) == 1)

        # もらった応援の一覧：まだのものと、受け取り済みで上のカードから消えたものの両方
        LED = "[...document.querySelectorAll('#ledList .led')].map(e => [e.querySelector('.a').textContent, e.querySelector('.n').textContent, e.querySelector('.s').textContent])"
        await adm.click("#ledBox summary"); await adm.wait_for_timeout(2500)
        check("ledger lists received and pending ones with totals", await adm.evaluate(LED) == [["¥1,000", "たろう", "受け取り済み"], ["¥500", "たろう", "まだ"]] and "受け取り済み ¥1,000（1件） ／ まだ ¥500（1件）" in await adm.text_content("#ledSum"), (await adm.evaluate(LED), await adm.text_content("#ledSum")))
        months = fs_call("GET", "ledger").get("documents", [])
        check("ledger is stored for other devices, with the link", len(months) == 1 and LINK in json.dumps(months), months)
        PP = "[...document.querySelectorAll('#ledList .led')].map(e => (e.querySelector('.pp') || {}).href || '')"
        check("link can still be opened after the coins are given and the card is gone", await adm.evaluate(PP) == [LINK, LINK], await adm.evaluate(PP))
        check("rules: ledger is for the admin only", fs_call("GET", "ledger", token=None) == 403 and fs_call("PATCH", "ledger/2026-12", token=None, body={"fields": {"items": {"mapValue": {"fields": {}}}}}) == 403)
        # 別の端末：この一覧ができる前に受け取った分（配信者の端末の控えだけにある）も入る。ルールを貼っていなくても、その端末では使える
        await h.evaluate("""() => { const A = JSON.parse(localStorage.getItem('hct-sc-v1')), t = Date.now();
          A.push({ id: 'oldgot0001', t: 'sc', name: 'むかし', text: '<b>がんばれ</b>', amount: 3000, at: t - 40 * 86400e3, got: true, vid: '' }, { id: 'oldwait001', t: 'sc', name: 'みかくにん', text: '', amount: 200, at: t - 41 * 86400e3, got: false, vid: '' }, { id: 'bad', name: 'x', amount: 1e9, at: t, got: true }); localStorage.setItem('hct-sc-v1', JSON.stringify(A)); }""")
        l2c = await b.new_context(viewport={"width": 390, "height": 844}); l2 = await l2c.new_page(); l2.on("pageerror", lambda e: errs.append("admin3: " + str(e))); l2.on("dialog", lambda d: asyncio.ensure_future(d.accept()))
        deny = lambda r: r.fulfill(status=403, headers={"Access-Control-Allow-Origin": "*"}, body="{}") if r.request.method != "OPTIONS" else r.continue_()
        await l2.route("**/documents/ledger**", deny); await l2.goto(ADMIN); await wait_for(l2, "!document.getElementById('loginBtn').disabled"); await l2.evaluate("__calTestLogin('u-op', 'op@example.com', 'Op')")
        await l2.wait_for_function("document.querySelectorAll('#lives .live.on').length === 1", timeout=25000); await l2.click("#ledBox summary"); await l2.wait_for_timeout(2500)
        want = [["¥1,000", "たろう", "受け取り済み"], ["¥500", "たろう", "まだ"], ["¥3,000", "むかし", "受け取り済み"], ["¥200", "みかくにん", "まだ"]]
        check("old received ones come from the streamer's phone, broken data does not", await l2.evaluate(LED) == want and "¥4,000（2件）" in await l2.text_content("#ledSum") and await l2.evaluate("!document.querySelector('#ledList b')"), (await l2.evaluate(LED), await l2.text_content("#ledSum")))
        check("without the new rules it still works here and says so", "この端末にだけ" in await l2.text_content("#ledNote"))
        await l2.locator("#ledBox").screenshot(path="dev/tests/shots/ledger-phone.png"); fits = await l2.evaluate("document.documentElement.scrollWidth <= 390")
        await l2.unroute("**/documents/ledger**"); await l2.click('.led:has(.n:text-is("みかくにん")) .rm'); await l2.wait_for_timeout(3000)
        await l2.reload(); await l2.wait_for_function("document.querySelectorAll('#lives .live.on').length === 1", timeout=25000); await l2.click("#ledBox summary"); await l2.wait_for_timeout(2500)
        check("removed one does not come back from the phone's copy; fits a phone", await l2.evaluate(LED) == want[:3] and fits and "この端末にだけ" not in await l2.text_content("#ledNote"), await l2.evaluate(LED))
        # 配信画面のチェックを外す・付けると、つながっている管理サイトの一覧も変わる
        TOG = "() => [...document.querySelectorAll('#scList .scitem')].find(r => r.textContent.includes('1,000')).querySelector('input').click()"
        await h.evaluate(TOG); a = await wait_for(l2, f"{LED}[0][2] === 'まだ'", 5000); await h.evaluate(TOG); z = await wait_for(l2, f"{LED}[0][2] === '受け取り済み'", 5000)
        l2pp = await l2.evaluate(PP)
        check("the streamer's own checkbox is followed", a and z)
        await l2.wait_for_timeout(2500); await l2c.close()
        await adm.evaluate("document.getElementById('ledBox').open = false"); await adm.reload(); await adm.wait_for_function("document.querySelectorAll('#lives .live.on').length === 1", timeout=25000); await adm.click("#ledBox summary"); await adm.wait_for_timeout(2000)
        check("the first device sees what the other one gathered", await adm.evaluate(LED) == want[:3], await adm.evaluate(LED))
        check("link survives check changes, other devices and reloads; none where it was never kept", await adm.evaluate(PP) == [LINK, LINK, ""] and l2pp == [LINK, LINK, ""], (await adm.evaluate(PP), l2pp))
        await adm.evaluate("document.getElementById('ledBox').open = false")

        # 前の管理サイトでカードを消してリンクがなくなった応援：消してから1時間以内なら、過去の時点から取り戻す
        asked = []
        async def past(r):
            asked.append(r.request.url)
            if "/supports/gone01" in r.request.url and len(asked) == 1: await r.fulfill(status=200, content_type="application/json", body=json.dumps({"name": "x", "fields": {"link": {"stringValue": LINK}}}))
            else: await r.fulfill(status=404, content_type="application/json", body="{}")
        await adm.route("**/documents/supports/*?readTime=*", past)
        await adm.evaluate("""() => { const k = 'hct-ledger-v1', j = JSON.parse(localStorage.getItem(k)); j.items.gone01 = { n: 'きえた', a: 5, x: '', h: 'A', at: Date.now() - 2 * 3600e3, st: 'got' }; j.dirty.gone01 = 1; localStorage.setItem(k, JSON.stringify(j)); }""")
        await adm.reload(); back = await wait_for(adm, f"((JSON.parse(localStorage.getItem('hct-ledger-v1')).items.gone01 || {{}}).l) === '{LINK}'", 25000)
        await adm.wait_for_timeout(2500); await adm.click("#ledBox summary"); await adm.wait_for_timeout(300)
        check("a deleted link is brought back from the recent past", back and "readTime=" in asked[0] and await adm.evaluate("[...document.querySelectorAll('#ledList .led')].find(e => e.textContent.includes('きえた')).querySelector('.pp').href") == LINK, asked)
        await adm.locator('.led:has(.n:text-is("きえた")) .rm').click(); await adm.unroute("**/documents/supports/*?readTime=*")
        await adm.evaluate("document.getElementById('ledBox').open = false"); await adm.wait_for_function("document.querySelectorAll('#lives .live.on').length === 1", timeout=25000)

        # 配信者がチェックでコインを渡す。リンクのカードは管理サイトに残り、コインの二重渡しも、合計からの漏れもない
        GIVE = "() => [...document.querySelectorAll('#scList .scitem')].find(r => r.textContent.includes('500')).querySelector('input').click()"
        coins = await v.evaluate("document.getElementById('coinN').textContent"); await h.evaluate(GIVE)
        check("streamer's checkbox gives the coins", await wait_for(v, "document.getElementById('coinN').textContent === '1500'", 6000) and "コインを渡す" in await h.text_content("#scList") and coins == "1000", coins)
        card = "#supList .sup"
        check("admin card stays with its link, says coins are given", await wait_for(adm, "!document.querySelector('#supList .sup .c').classList.contains('hidden')", 6000) and await adm.evaluate("document.querySelector('#supList .sup a').href") == LINK and not await adm.is_visible(card + " .nocoin"))
        await adm.wait_for_timeout(1500); await adm.click(card + " .got"); await adm.wait_for_timeout(1500)
        check("admin clears it: no second payment, counted as received", await v.evaluate("document.getElementById('coinN').textContent") == "1500" and await adm.locator(card).count() == 0 and "受け取り済み ¥4,500（3件）" in await adm.text_content("#ledSum"), await adm.text_content("#ledSum"))
        # リンクを送れなかったとき：配信者には見せず、あとで送り直す
        off = lambda r: r.abort(); await h.route("**/documents/supports/**", off)
        await v.click("#scOpen"); await v.wait_for_timeout(1700); await v.fill("#scName", "たろう"); await v.fill("#scAmount", "70"); await v.fill("#scText", ""); await v.fill("#scLink", LINK); await v.click("#scSend")
        kept = await wait_for(h, "JSON.parse(localStorage.getItem('hct-sc-v1')).some(x => x.amount === 70 && x.link)", 30000)
        seen = await h.evaluate("!!document.querySelector('#scList a')"); await h.unroute("**/documents/supports/**")
        await h.reload(); sent = await wait_for(h, "JSON.parse(localStorage.getItem('hct-sc-v1')).every(x => !x.link)", 15000)
        check("unsent link: hidden from the streamer, sent later by itself", kept and not seen and sent and any(d["fields"]["amount"]["integerValue"] == "70" for d in fs_call("GET", "supports").get("documents", [])), (kept, seen, sent))
        h.once("dialog", lambda d: asyncio.ensure_future(d.accept()))
        if not await h.evaluate("document.body.classList.contains('edit')"): await h.evaluate("document.getElementById('gear').click()")
        await h.click("#liveBtn"); await h.click("#liveStart"); await wait_for(h, "document.getElementById('liveStatus').textContent === '配信中'", 40000)
        await wait_for(v, "document.body.classList.contains('synced')", 40000); await v.wait_for_timeout(1500); tgs.clear(); mails.clear()

        # 通知の設定をしていない別の端末（パソコンなど）で管理サイトを開いても、配信者の端末に伝わっている設定を消さない
        CFG = "JSON.parse(localStorage.getItem('hct-push-v1') || '{}')"
        async def device(init=""):
            c = await b.new_context(viewport={"width": 820, "height": 1180}); await c.route("https://ntfy.sh/**", mail); await c.route("https://api.telegram.org/**", tg)
            if init: await c.add_init_script(init)
            q = await c.new_page(); q.on("pageerror", lambda e: errs.append("admin2: " + str(e))); q.on("dialog", lambda d: asyncio.ensure_future(d.accept())); await q.goto(ADMIN)
            await wait_for(q, "!document.getElementById('loginBtn').disabled"); await q.evaluate("__calTestLogin('u-op', 'op@example.com', 'Op')")
            await q.wait_for_function("document.querySelectorAll('#lives .live.on').length === 1", timeout=25000); await q.wait_for_timeout(1000); return q
        pc = await device(); cfg = await h.evaluate(CFG)
        check("another device without settings does not wipe the host's settings", cfg.get("topic") == topic and (cfg.get("tg") or {}).get("chat") == "4242", cfg)
        check("that device says it has no settings of its own", "この端末では" in await pc.text_content("#tgState") and "この端末では" in await pc.text_content("#pushState"), await pc.text_content("#tgState"))
        tgs.clear(); mails.clear()
        await v.click("#scOpen"); await v.wait_for_timeout(1700); await v.fill("#scName", "たろう"); await v.fill("#scAmount", "300"); await v.fill("#scLink", LINK); await v.click("#scSend"); await h.wait_for_timeout(2500)
        check("the next support still notifies the phone", len(tgs) == 1 and "300" in tgs[0]["text"] and len(mails) == 1, (tgs, mails))
        t2 = "hct-other-device-000001"
        pc2 = await device(f"localStorage.setItem('hct-admpush-v1', '{t2}')"); cfg = await h.evaluate(CFG)
        check("a device with only one of the two updates only that one", cfg.get("topic") == t2 and (cfg.get("tg") or {}).get("chat") == "4242", cfg)
        await pc2.context.close()
        # 「やめる」は今までどおり消える。配信者がつながっていない間に押しても、次につながったときに伝わる
        await pc.click("#pushBox summary"); await pc.click("#pushOff")
        check("turning ntfy off reaches the host, telegram stays", await wait_for(h, f"!{CFG}.topic && ({CFG}.tg || {{}}).chat === '4242'", 6000), await h.evaluate(CFG))
        await pc.context.close(); h.on("dialog", lambda d: asyncio.ensure_future(d.accept()))
        await h.reload(); await h.wait_for_timeout(1500)
        await adm.evaluate("document.getElementById('tgBox').open = true"); await adm.click("#tgOff"); await adm.wait_for_timeout(300)
        check("off is pressed while the host is away: not there yet", (await h.evaluate(CFG)).get("tg", {}).get("chat") == "4242" and "オフ" in await adm.text_content("#tgState"))
        if not await h.evaluate("document.body.classList.contains('edit')"): await h.evaluate("document.getElementById('gear').click()")
        await h.click("#liveBtn"); await h.click("#liveStart"); await wait_for(h, "document.getElementById('liveStatus').textContent === '配信中'", 40000)
        check("it reaches the host when it comes back", await wait_for(h, f"!{CFG}.tg", 40000), await h.evaluate(CFG))

        # 前に自動テストが本番に残した応援：偽リンクと完全に同じものだけを、100件を超えていても全部消す
        clear_supports = [d["name"].split("/")[-1] for d in fs_call("GET", "supports?pageSize=300").get("documents", [])]
        for d in clear_supports: fs_call("DELETE", f"supports/{d}")
        def put(i, link, ago): fs_call("PATCH", f"supports/{i}", body={"fields": {"id": {"stringValue": i}, "liveId": {"stringValue": "hct-x"}, "host": {"stringValue": "A"}, "name": {"stringValue": "たろう"}, "amount": {"integerValue": "500"},
            "text": {"stringValue": ""}, "link": {"stringValue": link}, "at": {"timestampValue": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - ago))}}})
        for i in range(130): put(f"junk{i:04d}", "https://pay.paypay.ne.jp/" + ("ABCDEF123456" if i % 2 else "abcDEF123456"), 100 + i)
        put("real01", LINK, 50); put("real02", "https://pay.paypay.ne.jp/ABCDEF1234567", 5000)
        await adm.goto(ADMIN.replace("&all=1", "")); await wait_for(adm, "document.querySelectorAll('#supList .sup').length === 2", 30000); await adm.wait_for_timeout(1500)
        left = sorted(d["name"].split("/")[-1] for d in fs_call("GET", "supports?pageSize=300").get("documents", []))
        check("leftover test supports are swept, real ones stay", left == ["real01", "real02"] and await adm.locator("#supList .sup").count() == 2, left[:5])
        check("ntfy and relay sections are hidden, telegram stays", not await adm.is_visible("#pushBox") and not await adm.is_visible("#iceBox") and await adm.is_visible("#tgBox"))
        check("no page errors", not errs, errs)
        await b.close()
    proc and proc.terminate(); eproc and eproc.terminate()
    ok = all(results); print(f"{sum(results)}/{len(results)} passed"); sys.exit(0 if ok else 1)

asyncio.run(main())
