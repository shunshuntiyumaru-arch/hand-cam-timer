"""このページからの配信（WebRTC）：配信する側1人と視聴者3人を、別々のブラウザで動かして確かめる。
待ち合わせサーバーは本番では PeerJS の公開サーバーだが、テストでは手元で動かす（?sig=127.0.0.1:9000）。
起動していなければ npx で立ち上げる。"""
import asyncio, subprocess, sys, time, urllib.request
from playwright.async_api import async_playwright

SIG = "127.0.0.1:9000"
URL = f"http://localhost:8765/index.html?sig={SIG}"
SHOTS = "dev/tests/shots"
PASS = "革命の部屋"
results = []
def check(name, cond, extra=""):
    results.append(bool(cond))
    print(("PASS " if cond else "FAIL ") + name + (("  " + str(extra)) if extra else ""))

def ensure_signal_server():
    def up():
        try: urllib.request.urlopen(f"http://{SIG}/peerjs/id", timeout=2); return True
        except Exception: return False
    if up(): return None
    proc = subprocess.Popen(["npx", "--yes", "peer@1.0.2", "--port", "9000", "--host", "127.0.0.1"],
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for _ in range(120):
        if up(): return proc
        time.sleep(1)
    raise SystemExit("待ち合わせサーバーを起動できませんでした")

async def wait_for(pg, expr, timeout=15000):
    try: await pg.wait_for_function(expr, timeout=timeout); return True
    except Exception: return False

async def main():
    proc = ensure_signal_server()
    async with async_playwright() as p:
        b = await p.chromium.launch(executable_path="/usr/bin/google-chrome", args=[
            "--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream", "--autoplay-policy=no-user-gesture-required"])
        mk = lambda: b.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2, is_mobile=True,
                                   has_touch=True, permissions=["camera", "microphone"])
        errs = []
        # ---- 配信する側
        hctx = await mk(); host = await hctx.new_page()
        host.on("pageerror", lambda e: errs.append("host: " + str(e)))
        await host.goto(URL); await host.wait_for_timeout(1500)
        await host.evaluate("""() => { const s = JSON.parse(localStorage.getItem('hct-settings-v1'));
            s.texts = [{id:'t1', text:'今日の目標', size:6, color:'#ffdd00', bg:true, x:50, y:62}];
            localStorage.setItem('hct-settings-v1', JSON.stringify(s)); }""")
        await host.reload(); await host.wait_for_timeout(1500)
        if not await host.evaluate("document.body.classList.contains('edit')"):
            await host.evaluate("document.getElementById('gear').click()")
        await host.click("#liveBtn")
        check("live pane opens", await host.is_visible("#liveStart"))
        check("mic on by default", await host.is_checked("#chkMic"))
        # パスワードを決めないと始められない
        await host.click("#liveStart"); await host.wait_for_timeout(500)
        check("cannot start without password", await host.text_content("#liveStatus") in ("", None) and await host.is_visible("#liveStart"))
        await host.fill("#inLivePass", PASS)
        check("password saved on host", await host.evaluate("JSON.parse(localStorage.getItem('hct-settings-v1')).live.pass") == PASS)
        await host.click("#liveStart")
        ok = await wait_for(host, "document.getElementById('liveStatus').textContent === '配信中'")
        check("host goes on air", ok, await host.text_content("#liveStatus"))
        link = await host.input_value("#liveUrl")
        check("watch link made", "#watch=hct-" in link and "sig=" in link, link)
        await host.screenshot(path=f"{SHOTS}/l0-host-panel.png")

        # ---- 視聴者3人
        viewers = []
        for i in range(3):
            c = await b.new_context(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True)
            v = await c.new_page(); v.on("pageerror", lambda e, i=i: errs.append(f"viewer{i}: " + str(e)))
            await v.goto(link); await v.wait_for_timeout(600)
            check(f"viewer{i}: password box", await v.is_visible("#watchPass") and await v.is_visible("#camStartBtn"))
            check(f"viewer{i}: nothing shown before password", not await v.is_visible("#counter"))
            await v.fill("#watchPass", PASS)
            await v.click("#camStartBtn")
            viewers.append(v)
        for i, v in enumerate(viewers):
            ok = await wait_for(v, "document.getElementById('video').videoWidth > 0")
            check(f"viewer{i}: video arrives", ok)
            check(f"viewer{i}: audio arrives", await v.evaluate("document.getElementById('video').srcObject?.getAudioTracks().length") == 1)
            # テストでは自動再生を許可しているので、最初から音が出ている（ボタンは出ない）はず
            check(f"viewer{i}: sound on (not muted)", not await v.evaluate("document.getElementById('video').muted")
                  and not await v.is_visible("#soundBtn"))
        ok = await wait_for(host, "document.getElementById('liveCount').textContent === '3'")
        check("host counts 3 viewers", ok, await host.text_content("#liveCount"))
        v0 = viewers[0]
        # 間違ったパスワードでは何も届かない。入れ直せば見られる
        bc = await b.new_context(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True)
        bad = await bc.new_page(); bad.on("pageerror", lambda e: errs.append("bad: " + str(e)))
        await bad.goto(link); await bad.wait_for_timeout(600)
        await bad.fill("#watchPass", "ちがう"); await bad.click("#camStartBtn")
        ok = await wait_for(bad, "document.getElementById('camMsgText').textContent === 'パスワードが違います'", 10000)
        check("wrong password rejected", ok, await bad.text_content("#camMsgText"))
        await bad.wait_for_timeout(1500)
        check("no video with wrong password", await bad.evaluate("document.getElementById('video').videoWidth") == 0
              and await bad.evaluate("!document.getElementById('video').srcObject"))
        check("no state with wrong password", not await bad.evaluate("document.body.classList.contains('synced')"))
        check("not counted on host", await host.text_content("#liveCount") == "3")
        check("password box shown again", await bad.is_visible("#watchPass"))
        # 何回間違えても締め出さない：あと2回間違えてから、正しく入れれば見られる
        for i in range(2):
            await bad.fill("#watchPass", f"ちがう{i}"); await bad.click("#camStartBtn")
            ok = await wait_for(bad, "document.getElementById('camMsgText').textContent === 'パスワードが違います' && !document.getElementById('watchPass').classList.contains('hidden')", 10000)
            check(f"wrong again #{i + 2} rejected, can retry", ok)
        await bad.fill("#watchPass", PASS); await bad.click("#camStartBtn")
        ok = await wait_for(bad, "document.getElementById('video').videoWidth > 0", 20000)
        check("correct after 3 wrong tries works", ok)
        await bc.close()
        await wait_for(host, "document.getElementById('liveCount').textContent === '3'", 20000)
        # 合ったパスワードは覚えていて、開き直すと入力を求めずにそのままつながる
        await v0.reload(); await v0.wait_for_timeout(300)
        check("password remembered (not asked again)", not await v0.is_visible("#watchPass") and not await v0.is_visible("#camStartBtn"))
        ok = await wait_for(v0, "document.getElementById('video').videoWidth > 0")
        check("rejoin with remembered password", ok)
        await wait_for(host, "document.getElementById('liveCount').textContent === '3'", 20000)
        check("viewer: no settings button", not await v0.is_visible("#gear"))
        check("viewer: text box synced", await v0.text_content("#texts .textov") == "今日の目標")
        check("viewer: own storage untouched", await v0.evaluate("localStorage.getItem('hct-settings-v1')") is None)

        # ---- 配信する側の操作が視聴者に届く
        await host.click("#doneBtn"); await host.wait_for_timeout(300)
        bx = await host.locator("#counter").bounding_box()
        await host.mouse.click(bx["x"] + bx["width"] / 2, bx["y"] + bx["height"] / 2); await host.wait_for_timeout(200)
        htxt = await host.text_content("#counterText")
        ok = await wait_for(v0, f"document.getElementById('counterText').textContent === {htxt!r}", 5000)
        check("counter +1 reaches viewer", ok, htxt)
        bx = await host.locator("#timer").bounding_box()
        await host.mouse.click(bx["x"] + bx["width"] / 2, bx["y"] + bx["height"] / 2)
        await host.wait_for_timeout(3200)
        ht, vt = await host.text_content("#timerText"), await v0.text_content("#timerText")
        check("timer running on viewer, same time", ht == vt and ht != "25:00", f"host {ht} / viewer {vt}")
        # 視聴者が問題数をタップしても変わらない
        n_before = await host.evaluate("JSON.parse(localStorage.getItem('hct-counter-v1')).n")
        bx = await v0.locator("#counter").bounding_box()
        await v0.mouse.click(bx["x"] + bx["width"] / 2, bx["y"] + bx["height"] / 2); await v0.wait_for_timeout(800)
        check("viewer tap changes nothing", await host.evaluate("JSON.parse(localStorage.getItem('hct-counter-v1')).n") == n_before)
        await host.screenshot(path=f"{SHOTS}/l1-host-live.png")
        await v0.screenshot(path=f"{SHOTS}/l2-viewer.png")

        # ---- カメラを再起動しても映像が続く
        await host.evaluate("document.getElementById('gear').click()"); await host.wait_for_timeout(200)
        await host.click(".tab[data-pane=p-cam]"); await host.click("#camRestart"); await host.wait_for_timeout(2500)
        t1 = await v0.evaluate("document.getElementById('video').currentTime"); await v0.wait_for_timeout(1500)
        t2 = await v0.evaluate("document.getElementById('video').currentTime")
        check("video keeps playing after camera restart", t2 > t1, f"{t1:.1f} -> {t2:.1f}")

        # ---- 視聴者が1人抜ける
        await viewers[2].context.close(); viewers.pop()
        ok = await wait_for(host, "document.getElementById('liveCount').textContent === '2'", 20000)
        check("viewer leaving is counted", ok, await host.text_content("#liveCount"))

        # ---- 止める → 視聴者は待機 → 再開で自動でつながり直す
        host.on("dialog", lambda d: asyncio.ensure_future(d.accept()))
        await host.click("#liveBtn"); await host.click("#liveStop")
        ok = await wait_for(v0, "!document.getElementById('camMsg').classList.contains('hidden')", 8000)
        check("viewer sees stopped message", ok, await v0.text_content("#camMsgText"))
        await host.wait_for_timeout(1000)
        await host.uncheck("#chkMic")
        await host.click("#liveStart")
        ok = await wait_for(host, "document.getElementById('liveStatus').textContent === '配信中'", 40000)
        check("host back on air (same link)", ok and await host.input_value("#liveUrl") == link)
        ok = await wait_for(v0, "document.getElementById('camMsg').classList.contains('hidden') && document.getElementById('video').videoWidth > 0", 30000)
        check("viewer reconnects automatically", ok)
        check("no audio when mic off", await v0.evaluate("document.getElementById('video').srcObject?.getAudioTracks().length") == 0)

        check("no page errors", not errs, errs)
        await b.close()
    if proc: proc.terminate()
    print(f"{sum(results)}/{len(results)} passed")
    sys.exit(0 if all(results) else 1)

if __name__ == "__main__":
    asyncio.run(main())
