"""視聴者のパスワードを覚えておく：一度合えば、次に開いたときは入力を求めずにそのままつながる。
配信者がパスワードを変えたら「パスワードが違います」で入力欄に戻ることも確かめる。
待ち合わせサーバーは test_live.py と同じく手元で動かす。"""
import asyncio
from playwright.async_api import async_playwright
from test_live import ensure_signal_server, wait_for, URL, PASS

results = []
def check(name, cond, extra=""):
    results.append(bool(cond))
    print(("PASS " if cond else "FAIL ") + name + (("  " + str(extra)) if extra else ""))

VIDEO = "document.getElementById('video').videoWidth > 0"

async def main():
    proc = ensure_signal_server()
    async with async_playwright() as p:
        b = await p.chromium.launch(executable_path="/usr/bin/google-chrome", args=[
            "--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream", "--autoplay-policy=no-user-gesture-required"])
        errs = []
        mk = lambda **k: b.new_context(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True, **k)
        host = await (await mk(permissions=["camera", "microphone"])).new_page()
        host.on("pageerror", lambda e: errs.append("host: " + str(e)))
        await host.goto(URL); await host.wait_for_timeout(1500)
        if not await host.evaluate("document.body.classList.contains('edit')"):
            await host.evaluate("document.getElementById('gear').click()")
        await host.click("#liveBtn")
        await host.fill("#inLivePass", PASS)
        await host.click("#liveStart")
        check("host on air", await wait_for(host, "document.getElementById('liveStatus').textContent === '配信中'"))
        link = await host.input_value("#liveUrl")

        v = await (await mk()).new_page(); v.on("pageerror", lambda e: errs.append("viewer: " + str(e)))
        await v.goto(link); await v.wait_for_timeout(500)
        check("first time: asks password", await v.is_visible("#watchPass"))
        await v.fill("#watchPass", PASS); await v.click("#camStartBtn")
        check("first time: watching", await wait_for(v, VIDEO))

        # 開き直す：入力を求めずにつながる
        await v.reload(); await v.wait_for_timeout(300)
        check("reopen: no password box", not await v.is_visible("#watchPass"))
        check("reopen: no start button to press", not await v.is_visible("#camStartBtn"))
        check("reopen: watching without typing", await wait_for(v, VIDEO))

        # 配信者がパスワードを変えた
        await host.fill("#inLivePass", "あたらしい")
        await host.wait_for_timeout(500)
        await v.reload()
        ok = await wait_for(v, "document.getElementById('camMsgText').textContent === 'パスワードが違います'", 15000)
        check("password changed: asks again", ok and await v.is_visible("#watchPass"), await v.text_content("#camMsgText"))
        check("password changed: old one forgotten", await v.input_value("#watchPass") == "")
        await v.fill("#watchPass", "あたらしい"); await v.click("#camStartBtn")
        check("new password works", await wait_for(v, VIDEO))
        await v.reload()
        check("new password remembered", await wait_for(v, VIDEO) and not await v.is_visible("#watchPass"))

        check("no page errors", not errs, errs)
        await b.close()
    if proc: proc.terminate()
    print(f"{sum(results)}/{len(results)} passed")

if __name__ == "__main__":
    asyncio.run(main())
