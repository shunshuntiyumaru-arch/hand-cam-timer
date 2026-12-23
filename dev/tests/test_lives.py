"""管理サイトの配信一覧：配信中なのに一覧に出ない、ということがないか。
登録の失敗・時計のずれ・管理サイトから直接つながらない配信・「片付ける」・途中で登録が消えた場合を確かめる。"""
import asyncio, sys, time
from playwright.async_api import async_playwright
from test_live import ensure_signal_server, wait_for, PASS
from test_admin import ensure_emulators, clear_emulators, fs_call, URL, ADMIN
results = []
def check(name, cond, extra=""):
    results.append(bool(cond)); print(("PASS " if cond else "FAIL ") + name + (("  " + str(extra)) if extra else ""), flush=True)
# 直接つながらない回線の代わり：中継だけに限り、中継サーバーはなし
NORTC = "(() => { const R = RTCPeerConnection; window.RTCPeerConnection = function (c) { return new R(Object.assign({}, c, { iceServers: [], iceTransportPolicy: 'relay' })); }; RTCPeerConnection.prototype = R.prototype; })()"
SKEW = "(() => { const D = Date, off = %d * 60000; window.Date = class extends D { constructor(...a) { if (a.length) super(...a); else super(D.now() + off); } static now() { return D.now() + off; } }; })()"
# 時計を進められるようにする（登録の載せ直しを確かめる用）
JUMP = "(() => { const D = Date; window.__off = 0; D.now = (n => () => n() + window.__off)(D.now.bind(D)); window.__long = []; const st = window.setTimeout; window.setTimeout = (f, ms, ...a) => ms >= 3600e3 ? __long.push(f) : st(f, ms, ...a); })()"
VIEW = """() => { const f = q => Object.fromEntries([...document.querySelectorAll(q)].map(e => [e.querySelector('.nm').textContent.split('　')[0], e.querySelector('.st').textContent])); return { main: f('#lives .live'), old: f('#olds .live') }; }"""
regs = lambda: sorted(d["fields"]["name"]["stringValue"] for d in fs_call("GET", "lives?pageSize=300").get("documents", []))

async def main():
    proc = ensure_signal_server(); eproc = ensure_emulators(); clear_emulators()
    async with async_playwright() as p:
        b = await p.chromium.launch(executable_path="/usr/bin/google-chrome", args=["--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream"])
        errs = []
        async def host(name, init=None, fail=0):
            c = await b.new_context(viewport={"width": 390, "height": 844}, permissions=["camera", "microphone"])
            if init: await c.add_init_script(init)
            h = await c.new_page(); h.on("pageerror", lambda e: errs.append(f"{name}: {e}")); h.on("dialog", lambda d: asyncio.ensure_future(d.accept())); n = [0]
            async def r(route):
                n[0] += 1
                if n[0] <= fail: await route.fulfill(status=429, headers={"Access-Control-Allow-Origin": "*"}, body="{}")
                else: await route.continue_()
            await h.route(lambda u: u.endswith(":commit") or "/lives/" in u, r)
            await h.goto(URL); await h.wait_for_timeout(1500)
            if not await h.evaluate("document.body.classList.contains('edit')"): await h.evaluate("document.getElementById('gear').click()")
            await h.click("#liveBtn"); await h.fill("#inLivePass", PASS); await h.fill("#inHostName", name); await h.uncheck("#chkMic"); await h.click("#liveStart")
            await wait_for(h, "document.getElementById('liveStatus').textContent === '配信中'", 40000); return h
        async def admin(init=None):
            c = await b.new_context()
            if init: await c.add_init_script(init)
            a = await c.new_page(); a.on("pageerror", lambda e: errs.append(f"admin: {e}")); a.on("dialog", lambda d: asyncio.ensure_future(d.accept())); await a.goto(ADMIN)
            await wait_for(a, "!document.getElementById('loginBtn').disabled", 30000); await a.evaluate("__calTestLogin('u-op', 'op@example.com', 'Op')"); return a
        async def until(a, ok, sec):
            t = time.time()
            while time.time() - t < sec:
                v = await a.evaluate(VIEW)
                if ok(v): return True
                await asyncio.sleep(.4)
            return False
        a = await admin(); await wait_for(a, "!document.getElementById('vDenied').classList.contains('hidden')", 15000)
        fs_call("PATCH", f"admins/{await a.text_content('#deniedUid')}", body={"fields": {"on": {"booleanValue": True}}})
        await a.reload(); await wait_for(a, "!document.getElementById('vMain').classList.contains('hidden')", 15000)
        base, fail, late, fast, end = await asyncio.gather(host("ふつう", JUMP), host("失敗", fail=1), host("遅れ", SKEW % -5), host("進み", SKEW % 780), host("終わる"))
        ON = "配信中"
        check("late clock, fast clock and a failed registration all appear without reloading", await until(a, lambda v: v["main"] == {k: ON for k in ("ふつう", "失敗", "遅れ", "進み", "終わる")}, 45), await a.evaluate(VIEW))
        await end.click("#liveStop")
        check("a finished live moves to the folded list", await until(a, lambda v: v["old"].get("終わる") == "配信していません" and len(v["main"]) == 4, 30), await a.evaluate(VIEW))

        # 直接つながらない管理サイト
        x = await admin(NORTC); far = {k: "配信中（つながりません）" for k in ("ふつう", "失敗", "遅れ", "進み")}
        check("unreachable lives stay on top, marked; the finished one is folded", await until(x, lambda v: v["main"] == far and v["old"] == {"終わる": "配信していません"}, 30), await x.evaluate(VIEW))
        check("the 'nobody is live' note is hidden, header counts them", not await x.is_visible("#noLives") and "配信中 4件（うち つながらない 4件）" in await x.text_content("#mainSub"), await x.text_content("#mainSub"))
        steady = True; t = time.time()
        while time.time() - t < 26: steady = steady and (await x.evaluate(VIEW))["main"] == far; await asyncio.sleep(.3)
        check("they do not flicker while it keeps retrying", steady)
        await x.click("#oldSum"); await x.click("#oldClear"); await asyncio.sleep(2)
        check("clean-up removes only the finished one", regs() == sorted(far), regs())

        # 登録が途中で消えても、続いている間の載せ直しで戻る。載せ直しても一覧に二重に出ず、古い登録は残らない
        for d in fs_call("GET", "lives").get("documents", []): fs_call("DELETE", "lives/" + d["name"].split("/")[-1])
        again = "() => { __off += 4 * 3600e3; __long.splice(0).forEach(f => f()); }"
        await base.evaluate(again); await asyncio.sleep(1.5); await a.reload()
        check("a live whose entry was lost comes back by itself", regs() == ["ふつう"] and await until(a, lambda v: v["main"] == {"ふつう": ON}, 20), (regs(), await a.evaluate(VIEW)))
        ids = lambda: [d["name"] for d in fs_call("GET", "lives").get("documents", [])]
        old = ids(); await base.evaluate(again); t = time.time()   # 管理サイトがすぐ片付けることもあるので、2件そろう瞬間は待たず、番号が入れ替わったかを見る
        while time.time() - t < 20 and (len(ids()) != 1 or ids() == old): await asyncio.sleep(.5)
        new = ids()
        v = await a.evaluate(VIEW); check("registering again leaves one row and one entry", len(old) == len(new) == 1 and new != old and regs() == ["ふつう"] and v["main"] == {"ふつう": ON} and await a.locator(".live").count() == 1, (old, new, regs(), v))
        check("no page errors", not errs, errs)
        await b.close()
    proc and proc.terminate(); eproc and eproc.terminate()
    print(f"{sum(results)}/{len(results)} passed"); sys.exit(0 if all(results) else 1)
if __name__ == "__main__": asyncio.run(main())
