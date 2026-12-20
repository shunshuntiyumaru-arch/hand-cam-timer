"""視聴者の画面の案内：パスワードを確かめる前後で、誤解を招く表示にならないか確かめる。
1. 配信していないときは、パスワードが違っても確かめられない →「配信が始まってから確かめます」と出す。予定欄も出さない
2. 配信が始まったら「パスワードが違います」になる
3. 配信は見つかったのに直接つながらない（回線の相性）→ 12秒で「配信者のスマホにつながりません」と出す
待ち合わせサーバーは test_live.py と同じく手元で動かす。"""
import asyncio
from playwright.async_api import async_playwright
from test_live import ensure_signal_server, wait_for, URL, PASS

results = []
def check(name, cond, extra=""):
    results.append(bool(cond))
    print(("PASS " if cond else "FAIL ") + name + (("  " + str(extra)) if extra else ""))

# 中継サーバーなしで「中継だけを使う」にして、直接つながらない回線をまねる
NO_DIRECT = """(() => {
  const R = window.RTCPeerConnection;
  function P(c, ...a) { return new R(Object.assign({}, c, { iceTransportPolicy: 'relay', iceServers: [] }), ...a); }
  P.prototype = R.prototype; Object.setPrototypeOf(P, R);
  window.RTCPeerConnection = P;
})();"""
MSG = "document.getElementById('camMsgText').textContent"

async def main():
    proc = ensure_signal_server()
    async with async_playwright() as p:
        b = await p.chromium.launch(executable_path="/usr/bin/google-chrome", args=[
            "--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream", "--autoplay-policy=no-user-gesture-required"])
        errs = []
        hctx = await b.new_context(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True,
                                   permissions=["camera", "microphone"])
        host = await hctx.new_page(); host.on("pageerror", lambda e: errs.append("host: " + str(e)))
        await host.goto(URL); await host.wait_for_timeout(1500)
        if not await host.evaluate("document.body.classList.contains('edit')"):
            await host.evaluate("document.getElementById('gear').click()")
        await host.click("#liveBtn")
        await host.fill("#inLivePass", PASS)
        link = await host.input_value("#liveUrl")

        # 1. 配信していないときに、違うパスワードを入れる
        vc = await b.new_context(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True)
        v = await vc.new_page(); v.on("pageerror", lambda e: errs.append("viewer: " + str(e)))
        await v.goto(link); await v.wait_for_timeout(500)
        await v.fill("#watchPass", "ちがう"); await v.click("#camStartBtn")
        ok = await wait_for(v, MSG + ".includes('パスワードは配信が始まってから確かめます')", 10000)
        check("offline: says password is checked after start", ok, await v.text_content("#camMsgText"))
        check("offline: no misleading 'no schedule'", not await v.is_visible("#schedBox"))

        # 2. 配信が始まると、違うと言われる
        await host.click("#liveStart")
        await wait_for(host, "document.getElementById('liveStatus').textContent === '配信中'")
        ok = await wait_for(v, MSG + " === 'パスワードが違います'", 15000)
        check("on air: wrong password rejected", ok, await v.text_content("#camMsgText"))
        await v.fill("#watchPass", PASS); await v.click("#camStartBtn")
        check("first message is checking password", "パスワードを確かめています" in (await v.text_content("#camMsgText")), await v.text_content("#camMsgText"))
        check("right password: video arrives", await wait_for(v, "document.getElementById('video').videoWidth > 0", 15000))
        await vc.close()

        # 3. 直接つながらない回線
        nc = await b.new_context(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True)
        await nc.add_init_script(NO_DIRECT)
        n = await nc.new_page(); n.on("pageerror", lambda e: errs.append("nat: " + str(e)))
        await n.goto(link); await n.wait_for_timeout(500)
        await n.fill("#watchPass", PASS); await n.click("#camStartBtn")
        ok = await wait_for(n, MSG + ".includes('配信者のスマホにつながりません')", 20000)
        check("no direct route: says it cannot connect", ok, await n.text_content("#camMsgText"))
        check("no direct route: no video", await n.evaluate("document.getElementById('video').videoWidth") == 0)

        check("no page errors", not errs, errs)
        await b.close()
    if proc: proc.terminate()
    print(f"{sum(results)}/{len(results)} passed")

if __name__ == "__main__":
    asyncio.run(main())
