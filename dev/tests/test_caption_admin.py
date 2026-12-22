"""字幕を管理サイトで見て直す：直した文が視聴者の画面でその場で入れ替わるか、直している間は消えないか、開いている間だけ動くか。
音声認識は test_caption.py と同じ偽物、Firebase はエミュレーターを使う"""
import asyncio
from playwright.async_api import async_playwright
from test_live import ensure_signal_server, wait_for, PASS
from test_admin import ensure_emulators, clear_emulators, fs_call, URL, ADMIN
from test_caption import FAKE, CAP, SHOWN

results = []
def check(name, cond, extra=""):
    results.append(bool(cond)); print(("PASS " if cond else "FAIL ") + name + (("  " + str(extra)) if extra else ""))
SHORT = "const CAP_LINE = 60, CAP_ALL = 100, CAP_ROWS = 3, CAP_KEEP = 20000, CAP_HOLD = 30000"

async def main():
    proc = ensure_signal_server(); ensure_emulators(); clear_emulators()
    async with async_playwright() as p:
        b = await p.chromium.launch(executable_path="/usr/bin/google-chrome", args=["--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream", "--autoplay-policy=no-user-gesture-required",
            "--disable-features=LocalNetworkAccessChecks,BlockInsecurePrivateNetworkRequests,PrivateNetworkAccessSendPreflights"])   # 差し替えたページ（quick）から手元のサーバーへの通信を止めさせない
        errs = []
        async def page(who, **k):
            c = await b.new_context(viewport={"width": 390, "height": 844}, permissions=["camera", "microphone"], **k)
            q = await c.new_page(); q.on("pageerror", lambda e: errs.append(f"{who}: {e}")); q.on("dialog", lambda d: asyncio.ensure_future(d.accept())); return q
        h = await page("host"); await h.context.add_init_script(FAKE)
        html = open('index.html', encoding='utf-8').read(); assert SHORT in html
        async def quick(r):                            # 待ち時間を短くする：出しておく時間を20秒→6秒
            await r.fulfill(body=html.replace(SHORT, SHORT.replace("20000", "6000")), content_type="text/html; charset=utf-8")
        await h.route("**/index.html*", quick); await h.goto(URL); await h.wait_for_timeout(1500)
        if not await h.evaluate("document.body.classList.contains('edit')"): await h.evaluate("document.getElementById('gear').click()")
        await h.click("#liveBtn"); await h.fill("#inLivePass", PASS); await h.click("#liveStart"); await wait_for(h, "document.getElementById('liveStatus').textContent === '配信中'")
        link = await h.input_value("#liveUrl")
        v = await page("viewer"); await v.goto(link); await v.wait_for_timeout(500); await v.fill("#watchPass", PASS); await v.click("#camStartBtn"); await wait_for(v, "document.body.classList.contains('chaton')")

        a = await page("admin"); await a.goto(ADMIN); await wait_for(a, "!document.getElementById('loginBtn').disabled"); await a.evaluate("__calTestLogin('u-op', 'op@example.com', 'Op')")
        await wait_for(a, "!document.getElementById('vDenied').classList.contains('hidden')", 10000)
        fs_call("PATCH", f"admins/{await a.text_content('#deniedUid')}", body={"fields": {"on": {"booleanValue": True}}})
        await a.reload(); await wait_for(a, "document.querySelectorAll('#lives .live.on').length === 1", 30000); await a.click("#lives .live summary")
        check("admin not looking: voice is not turned into text", await h.evaluate("__recs.length") == 0)
        await a.click(".capw")
        check("opening it starts the recognition even if no viewer has captions on", await wait_for(h, "__on().length === 1", 4000))
        check("host is told captions are being made, not by whom", await wait_for(h, "document.getElementById('capState').textContent.includes('字幕')", 2000) and "管理" not in await h.text_content("#capState"))
        await v.click("#capBtn"); await v.wait_for_timeout(500)

        say = lambda x, fin="true": h.evaluate(f"__on()[0].say('{x}', {fin})")
        row = lambda n=0: a.locator(".capl .cr").nth(n)
        async def has(x, n=0, ms=3000): return await wait_for(a, f"((document.querySelectorAll('.capl .cr input')[{n}] || {{}}).value) === '{x}'", ms)
        await say("革命を使います"); check("admin sees the sentence", await has("革命を使います"))
        await row().locator("input").focus(); await a.wait_for_timeout(7500)
        check("kept on the viewers' screens while being edited", await v.evaluate(CAP) == "革命を使います" and await v.evaluate(SHOWN))
        await row().locator("input").fill("確率を使います"); await row().locator("input").press("Enter")
        check("Enter: corrected on the viewer at once", await wait_for(v, f"{CAP} === '確率を使います'", 2000))
        check("disappears by itself afterwards", await wait_for(v, f"!({SHOWN})", 9000))
        await row().locator("input").fill("確率の問題です"); await row().get_by_text("直す").click()
        check("correcting one that is gone shows it again", await wait_for(v, f"{CAP} === '確率の問題です' && {SHOWN}", 2000))

        await say("次は美文の", "false"); await has("次は美文の")
        await row().locator("input").fill("次は微分の"); await say("次は美文の問題", "false"); await a.wait_for_timeout(600)
        check("typing is not overwritten by new words", await row().locator("input").input_value() == "次は微分の")
        await row().locator("input").press("Enter")
        check("words spoken meanwhile are kept after the correction", await wait_for(v, f"{CAP}.endsWith('次は微分の問題')", 2000), await v.evaluate(CAP))
        await say("次は美文の問題を解きます")
        check("the rest of the sentence follows the correction", await wait_for(v, f"{CAP}.endsWith('次は微分の問題を解きます')", 2000), await v.evaluate(CAP))
        await say("まずい言葉"); await has("まずい言葉"); await a.screenshot(path="dev/tests/shots/cap-admin.png", full_page=True); await v.screenshot(path="dev/tests/shots/cap-edit-viewer.png")
        check("fits a phone", await a.evaluate("document.documentElement.scrollWidth <= 390"))
        await row().get_by_text("消す").click()
        check("delete takes it off the viewer", await wait_for(v, f"!{CAP}.includes('まずい')", 2000))
        await say("x"); await has("x"); await row().locator("input").fill("<b>太字</b>"); await row().locator("input").press("Enter")
        check("correction is plain text", await wait_for(v, f"{CAP}.includes('<b>太字</b>')", 2000) and await v.evaluate("!document.querySelector('#cap b')"))

        await v.click("#capBtn"); await h.wait_for_timeout(700); on = await h.evaluate("__on().length")
        await a.click(".capw"); check("closing it stops the recognition when no viewer wants captions", on == 1 and await wait_for(h, "__on().length === 0", 3000) and await a.locator(".capl .cr").count() == 0)
        await a.click(".capw"); await wait_for(h, "__on().length === 1", 3000); await a.wait_for_timeout(12000)
        check("keeps going while the admin page is open", await h.evaluate("__on().length") == 1)
        await a.close()                                # 閉じた知らせが届かなくても、合図が途切れれば止まる
        check("admin page closed: stops too", await wait_for(h, "__on().length === 0", 45000))
        check("no page errors", not errs, errs)
        await b.close()
    if proc: proc.terminate()
    print(f"\n{sum(results)}/{len(results)} passed")
if __name__ == "__main__":
    asyncio.run(main())
