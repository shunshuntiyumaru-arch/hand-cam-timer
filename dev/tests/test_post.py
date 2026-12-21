"""iPad など別の端末からノートを送る：投稿用リンク（#post=配信の番号.合言葉）で撮る・選ぶと、配信中の端末に届き、視聴者にも配られる"""
import asyncio, sys, base64
from playwright.async_api import async_playwright
sys.path.insert(0, "dev/tests")
from test_live import ensure_signal_server, wait_for

URL = "http://localhost:8765/index.html?sig=127.0.0.1:9000"
SHOTS = "dev/tests/shots"
PASS = "革命の部屋"
results = []
def check(name, cond, extra=""):
    results.append(bool(cond))
    print(("PASS " if cond else "FAIL ") + name + (("  " + str(extra)) if extra else ""))

# 白地に黒い線のノートっぽい PNG（Chrome で作る）
MAKE_PNG = """(() => { const c = document.createElement('canvas'); c.width = 900; c.height = 1200; const g = c.getContext('2d');
  g.fillStyle = '#fff'; g.fillRect(0, 0, 900, 1200); g.strokeStyle = '#88a'; for (let y = 60; y < 1200; y += 50) { g.beginPath(); g.moveTo(0, y); g.lineTo(900, y); g.stroke(); }
  g.fillStyle = '#123'; g.font = '60px sans-serif'; g.fillText('x^2 + 3x = 10', 80, 200); return c.toDataURL('image/png').split(',')[1]; })()"""
NOTES = "document.getElementById('notesTotal').textContent"
ST = "document.getElementById('postStatus').textContent"
CONN = "(document.querySelector('#postList .pi .s') || {textContent: ''}).textContent"

async def main():
    proc = ensure_signal_server()
    async with async_playwright() as p:
        b = await p.chromium.launch(executable_path="/usr/bin/google-chrome", args=[
            "--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream", "--autoplay-policy=no-user-gesture-required"])
        errs = []
        hctx = await b.new_context(viewport={"width": 390, "height": 844}, permissions=["camera", "microphone"])
        host = await hctx.new_page(); host.on("pageerror", lambda e: errs.append("host: " + str(e)))
        host.on("dialog", lambda d: asyncio.ensure_future(d.accept()))
        await host.goto(URL); await host.wait_for_timeout(1500)
        if not await host.evaluate("document.body.classList.contains('edit')"):
            await host.evaluate("document.getElementById('gear').click()")
        await host.click("#liveBtn")
        await host.evaluate("document.querySelector('.postbox').open = true")
        post = await host.input_value("#postUrl")
        check("host: post link has id and key", "#post=" in post and "." in post.split("#post=")[1] and len(post.split(".")[-1]) >= 20, post)
        check("post link is not the watch link", post != await host.input_value("#liveUrl"))
        png = base64.b64decode(await host.evaluate(MAKE_PNG))

        # 配信前に iPad で開く → 待っている。先に写真を選んでおける
        ictx = await b.new_context(viewport={"width": 820, "height": 1180})
        ipad = await ictx.new_page(); ipad.on("pageerror", lambda e: errs.append("ipad: " + str(e)))
        await ipad.goto(post)
        check("ipad: poster screen only", await ipad.is_visible("#postView") and not await ipad.is_visible("#stage"))
        check("ipad: no guide text at all", (await ipad.evaluate("document.getElementById('postView').innerText.replace(/\\s+/g, '')")).startswith("📷撮って送る🖼️写真を選んで送る"))
        await ipad.set_input_files("#postPick", files=[{"name": "n1.png", "mimeType": "image/png", "buffer": png}])
        check("ipad: says live not started after 8s", await wait_for(ipad, ST + ".includes('配信が始まっていません')", 15000), await ipad.evaluate(ST))
        check("ipad: queued until connected", await wait_for(ipad, "document.querySelector('#postList .pi .s').textContent.includes('つながったら')", 5000))

        # 配信を始めると、つながってまとめて届く
        await host.fill("#inLivePass", PASS); await host.uncheck("#chkMic")
        await host.click("#liveStart")
        await wait_for(host, "document.getElementById('liveStatus').textContent === '配信中'")
        check("ipad: notice gone once connected", await wait_for(ipad, ST + " === ''", 10000), await ipad.evaluate(ST))
        check("host: queued note arrives", await wait_for(host, NOTES + " === '1枚'", 10000), await host.evaluate(NOTES))
        check("ipad: marked delivered", await wait_for(ipad, "document.querySelector('#postList .pi.ok') !== null", 5000))
        check("host: no poster-connected notice", await host.evaluate("!document.getElementById('postWho')") and "投稿用の端末" not in await host.evaluate("document.body.innerText"))

        # 視聴者が入る → 投稿用の端末は視聴者に数えない。iPad から送ったノートは視聴者にも届く
        link = await host.input_value("#liveUrl")
        await host.click("#doneBtn"); await host.wait_for_timeout(300)
        vctx = await b.new_context(viewport={"width": 390, "height": 844})
        v = await vctx.new_page(); v.on("pageerror", lambda e: errs.append("viewer: " + str(e)))
        await v.goto(link); await v.fill("#watchPass", PASS); await v.click("#camStartBtn")
        await wait_for(v, "!document.getElementById('chatBar').classList.contains('hidden')", 15000)
        check("viewer count excludes the poster", await wait_for(v, "document.getElementById('watchN').textContent === '1'", 5000))
        check("viewer got the earlier note", await wait_for(v, "!document.getElementById('notesOpen').classList.contains('hidden')", 8000))
        await ipad.set_input_files("#postPick", files=[{"name": "n2.png", "mimeType": "image/png", "buffer": png}, {"name": "n3.png", "mimeType": "image/png", "buffer": png}])
        check("two more notes reach host", await wait_for(host, NOTES + " === '3枚'", 10000), await host.evaluate(NOTES))
        check("viewer has 3 notes", await wait_for(v, "document.getElementById('notesNew').textContent === '3'", 8000), await v.text_content("#notesNew"))
        await ipad.screenshot(path=f"{SHOTS}/p0-ipad.png")

        # 合言葉が違うリンクは使えない
        bad = post.rsplit(".", 1)[0] + ".zzzzzzzzzzzzzzzzzzzzzzzz"
        xctx = await b.new_context(); x = await xctx.new_page()
        await x.goto(bad)
        check("wrong key rejected", await wait_for(x, ST + ".includes('使えません')", 15000), await x.evaluate(ST))
        await x.set_input_files("#postPick", files=[{"name": "x.png", "mimeType": "image/png", "buffer": png}])
        await x.wait_for_timeout(1500)
        check("wrong key: nothing posted", await host.evaluate(NOTES) == "3枚")

        # 配信者が「新しいリンクにする」と、前のリンクは使えなくなる
        await host.evaluate("document.getElementById('gear').click()"); await host.click("#liveBtn")
        await host.evaluate("document.querySelector('.postbox').open = true")
        await host.click("#postNew")
        check("old link stops working", await wait_for(ipad, ST + ".includes('使えません')", 8000), await ipad.evaluate(ST))
        new = await host.input_value("#postUrl")
        check("new link differs", new != post)

        check("no page errors", not errs, errs)
        await b.close()
    if proc: proc.terminate()
    print(f"{sum(results)}/{len(results)} passed")
    sys.exit(0 if all(results) else 1)

asyncio.run(main())
