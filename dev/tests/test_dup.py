"""同じ視聴用リンクで、2台（2つのブラウザ）から同時に配信しようとしたとき。
後から始めたほうに「ほかのスマホかタブでもう配信中です」とすぐ出て、先に始めた配信と視聴者はそのまま続くことを確かめる。
別々のリンクなら、2人同時に配信できることも確かめる。待ち合わせサーバーは test_live.py と同じく手元で動かす。"""
import asyncio, json
from playwright.async_api import async_playwright
from test_live import ensure_signal_server, wait_for, URL, PASS

results = []
def check(name, cond, extra=""):
    results.append(bool(cond))
    print(("PASS " if cond else "FAIL ") + name + (("  " + str(extra)) if extra else ""))

ON = "document.getElementById('liveStatus').textContent === '配信中'"

async def main():
    proc = ensure_signal_server()
    async with async_playwright() as p:
        b = await p.chromium.launch(executable_path="/usr/bin/google-chrome", args=[
            "--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream", "--autoplay-policy=no-user-gesture-required"])
        errs = []

        async def host(live_id, tag):
            c = await b.new_context(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True,
                                    permissions=["camera", "microphone"])
            if live_id:
                await c.add_init_script(f"localStorage.setItem('hct-live-v1', {json.dumps(json.dumps({'id': live_id}))});")
            h = await c.new_page(); h.on("pageerror", lambda e: errs.append(tag + ": " + str(e)))
            await h.goto(URL); await h.wait_for_timeout(1500)
            if not await h.evaluate("document.body.classList.contains('edit')"):
                await h.evaluate("document.getElementById('gear').click()")
            await h.click("#liveBtn")
            await h.fill("#inLivePass", PASS)
            return h

        same = "hct-dupcheck01"
        a = await host(same, "A")
        await a.click("#liveStart")
        check("A on air", await wait_for(a, ON))
        link = await a.input_value("#liveUrl")

        vc = await b.new_context(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True)
        v = await vc.new_page(); v.on("pageerror", lambda e: errs.append("viewer: " + str(e)))
        await v.goto(link); await v.wait_for_timeout(500)
        await v.fill("#watchPass", PASS); await v.click("#camStartBtn")
        check("viewer watching A", await wait_for(v, "document.getElementById('video').videoWidth > 0"))

        bh = await host(same, "B")
        check("B has same link", await bh.input_value("#liveUrl") == link)
        await bh.click("#liveStart")
        ok = await wait_for(bh, "!document.getElementById('liveNotice').classList.contains('hidden')", 15000)
        msg = await bh.text_content("#liveNotice")
        check("B told the link is already on air", ok and "もう配信中" in msg, msg)
        check("B back to start button", await bh.is_visible("#liveStart"))
        check("B does not suggest a new link", "新しいリンク" not in msg)
        await a.wait_for_timeout(1500)
        check("A still on air", await a.evaluate(ON))
        check("viewer still watching A", await v.evaluate("document.getElementById('video').videoWidth > 0 && document.getElementById('camMsg').classList.contains('hidden')"))

        # A が止めたら、B から始められる
        a.on("dialog", lambda d: asyncio.ensure_future(d.accept()))
        await a.click("#liveStop")
        await bh.wait_for_timeout(1500)
        await bh.click("#liveStart")
        check("B can start after A stops", await wait_for(bh, ON, 45000), await bh.text_content("#liveStatus"))
        check("notice cleared", not await bh.is_visible("#liveNotice"))

        # 別々のリンクなら同時に配信できる
        c2 = await host(None, "C")
        await c2.click("#liveStart")
        check("another person (other link) on air at the same time", await wait_for(c2, ON) and await bh.evaluate(ON))

        check("no page errors", not errs, errs)
        await b.close()
    if proc: proc.terminate()
    print(f"{sum(results)}/{len(results)} passed")

if __name__ == "__main__":
    asyncio.run(main())
