"""コメントと PayPay の応援：配信1人＋視聴2人で確かめる（待ち合わせサーバーは test_live.py と同じく手元で動かす）"""
import asyncio, sys, time
from playwright.async_api import async_playwright
sys.path.insert(0, "dev/tests")
from test_live import ensure_signal_server, wait_for

URL = "http://localhost:8765/index.html?sig=127.0.0.1:9000&fb=emu"
SHOTS = "dev/tests/shots"
PASS = "革命の部屋"
LINK = "https://pay.paypay.ne.jp/abcDEF123456"
results = []
def check(name, cond, extra=""):
    results.append(bool(cond))
    print(("PASS " if cond else "FAIL ") + name + (("  " + str(extra)) if extra else ""))

async def main():
    from test_admin import ensure_emulators; ensure_emulators()   # 応援の記録先（本番には書かない）
    proc = ensure_signal_server()
    async with async_playwright() as p:
        b = await p.chromium.launch(executable_path="/usr/bin/google-chrome", args=[
            "--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream", "--autoplay-policy=no-user-gesture-required"])
        errs = []
        hctx = await b.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2, is_mobile=True,
                                   has_touch=True, permissions=["camera", "microphone"])
        host = await hctx.new_page(); host.on("pageerror", lambda e: errs.append("host: " + str(e)))
        host.on("dialog", lambda d: asyncio.ensure_future(d.accept()))
        await host.goto(URL); await host.wait_for_timeout(1500)
        if not await host.evaluate("document.body.classList.contains('edit')"):
            await host.evaluate("document.getElementById('gear').click()")
        await host.click("#liveBtn")
        check("host: no support yet", await host.text_content("#scTotal") == "まだありません")
        await host.fill("#inLivePass", PASS); await host.uncheck("#chkMic")
        await host.click("#liveStart")
        await wait_for(host, "document.getElementById('liveStatus').textContent === '配信中'")
        link = await host.input_value("#liveUrl")

        vs = []
        for i in range(2):
            c = await b.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2, is_mobile=True, has_touch=True)
            v = await c.new_page(); v.on("pageerror", lambda e, i=i: errs.append(f"viewer{i}: " + str(e)))
            await v.goto(link); await v.wait_for_timeout(500)
            check(f"viewer{i}: no comment bar before joining", not await v.is_visible("#chatBar"))
            await v.fill("#watchPass", PASS); await v.click("#camStartBtn")
            ok = await wait_for(v, "!document.getElementById('chatBar').classList.contains('hidden')")
            check(f"viewer{i}: comment bar after joining", ok)
            vs.append(v)
        a, bb = vs
        await host.click("#doneBtn"); await host.wait_for_timeout(300)

        # コメント：名前がないと送れない → 名前を入れて送る → 全員に届く
        await a.fill("#chatName", "")
        await a.evaluate("document.getElementById('chatName').classList.add('hidden')")
        await a.fill("#chatText", "がんばれ"); await a.click("#chatSend"); await a.wait_for_timeout(300)
        check("comment needs a name", await a.is_visible("#chatName") and await a.input_value("#chatText") == "がんばれ")
        await a.fill("#chatName", "たろう"); await a.click("#chatSend")
        t0 = time.time()
        expr = "[...document.querySelectorAll('#chat .chatmsg')].some(m => m.textContent.includes('たろう') && m.textContent.includes('がんばれ'))"
        check("comment shown to host", await wait_for(host, expr, 8000))
        # 配信者には大きく知らせる（上に出るカード＋画面のふちが光る）
        check("host: big alert shown", await wait_for(host, "document.getElementById('hostAlert').classList.contains('in')", 3000))
        check("host: alert has name and text", "たろう" in await host.text_content("#hostAlert") and "がんばれ" in await host.text_content("#hostAlert"))
        check("host: edge glows", await host.evaluate("document.getElementById('edgeGlow').classList.contains('on')"))
        await host.screenshot(path=f"{SHOTS}/s9-host-alert.png")
        check("viewer: no alert", not await a.is_visible("#hostAlert") or not await a.evaluate("document.getElementById('hostAlert').classList.contains('in')"))
        check("comment shown to other viewer", await wait_for(bb, expr, 8000))
        check("comment shown to sender", await wait_for(a, expr, 8000))
        check("comment box cleared, name hidden", await a.input_value("#chatText") == "" and not await a.is_visible("#chatName"))
        check("name remembered", await a.evaluate("localStorage.getItem('hct-chatname-v1')") == "たろう")
        # 文字は HTML として扱わない
        await a.wait_for_timeout(1600)
        await a.fill("#chatText", "<b>太字</b><img src=x onerror=alert(1)>"); await a.click("#chatSend")
        await wait_for(host, "[...document.querySelectorAll('#chat .chatmsg')].some(m => m.textContent.includes('<b>太字</b>'))", 8000)
        check("comment is plain text (no HTML)", await host.evaluate("!document.querySelector('#chat img') && !document.querySelector('#chat .chatmsg b')"))

        # 配信者のコメント：💬 で入力欄を出して送る → 視聴者に「配信者」の印つきで届く
        check("host: 💬 shown on the live screen", await host.is_visible("#hostChatBtn"))
        check("host: comment bar hidden until 💬", not await host.is_visible("#chatBar"))
        await host.click("#hostChatBtn")
        check("host: comment bar asks for a name first, no ¥", await host.is_visible("#chatName") and not await host.is_visible("#scOpen"))
        await host.fill("#chatText", "みんなありがとう"); await host.press("#chatText", "Enter"); await host.wait_for_timeout(200)
        check("host: cannot send without a name", await host.input_value("#chatText") == "みんなありがとう")
        await host.fill("#chatName", "はると"); await host.press("#chatText", "Enter")
        hexpr = "[...document.querySelectorAll('#chat .chatmsg.host')].some(m => m.querySelector('.n').textContent === 'はると' && m.textContent.includes('みんなありがとう'))"
        check("host comment shown to host", await wait_for(host, hexpr, 3000))
        check("host comment shown to viewer with host style", await wait_for(a, hexpr, 8000))
        check("host comment shown to other viewer", await wait_for(bb, hexpr, 8000))
        check("viewer comment is not host style", await a.evaluate("[...document.querySelectorAll('#chat .chatmsg')].filter(m => m.textContent.includes('たろう')).every(m => !m.classList.contains('host'))"))
        check("no 配信者 label on host comment", await a.evaluate("!document.querySelector('#chat .chatmsg.host').textContent.includes('配信者')"))
        check("host name hidden after sending, saved", not await host.is_visible("#chatName") and await host.evaluate("JSON.parse(localStorage.getItem('hct-settings-v1')).live.hname") == "はると")
        bg = await a.evaluate("getComputedStyle(document.querySelector('#chat .chatmsg.host')).borderTopColor")
        check("host comment has blue border", bg == "rgb(76, 194, 255)", bg)
        # 視聴者が名前を「配信者」にしても、配信者の印はつかない
        await a.wait_for_timeout(1600)
        await a.evaluate("document.getElementById('chatName').classList.remove('hidden')")
        await a.fill("#chatName", "配信者"); await a.fill("#chatText", "なりすまし"); await a.click("#chatSend")
        fake = "[...document.querySelectorAll('#chat .chatmsg')].find(m => m.textContent.includes('なりすまし'))"
        await wait_for(bb, f"!!{fake}", 8000)
        check("viewer named 配信者 has no host style", await bb.evaluate(f"!{fake}.classList.contains('host')"))
        check("viewer named 配信者 is renamed", await bb.evaluate(f"{fake}.querySelector('.n').textContent") == "配信者（視聴者）")
        await a.wait_for_timeout(1600)
        await a.evaluate("document.getElementById('chatName').classList.remove('hidden')")
        await a.fill("#chatName", "はると"); await a.fill("#chatText", "なりすまし2"); await a.click("#chatSend")
        fake2 = "[...document.querySelectorAll('#chat .chatmsg')].find(m => m.textContent.includes('なりすまし2'))"
        await wait_for(bb, f"!!{fake2}", 8000)
        check("viewer using host's name is renamed", await bb.evaluate(f"{fake2}.querySelector('.n').textContent") == "はると（視聴者）"
              and await bb.evaluate(f"!{fake2}.classList.contains('host')"))
        await a.evaluate("document.getElementById('chatName').value = 'たろう'; localStorage.setItem('hct-chatname-v1', 'たろう')")
        await a.wait_for_timeout(300)
        await a.screenshot(path=f"{SHOTS}/c0-viewer-host-comment.png")
        await host.click("#hostChatBtn")
        check("host: 💬 closes the bar", not await host.is_visible("#chatBar"))

        # 応援：シートを開く → 送金リンクでないと送れない → 送ると全員に大きく出る
        await a.wait_for_timeout(1600)
        await a.click("#scOpen")
        check("support sheet opens", await a.is_visible("#scSheet"))
        check("sheet name prefilled", await a.input_value("#scName") == "たろう")
        await a.fill("#scAmount", "500"); await a.fill("#scText", "応援してる")
        pv = await a.evaluate("(() => { const el = document.getElementById('scPrev'), d = document.createElement('div'); d.style.background = getComputedStyle(el).getPropertyValue('--sc-b'); document.body.appendChild(d); const c = getComputedStyle(d).backgroundColor; d.remove(); return c; })()")
        check("preview shows color for ¥500", pv == "rgb(29, 233, 182)", pv)
        await a.fill("#scLink", "https://example.com/pay"); await a.click("#scSend"); await a.wait_for_timeout(300)
        check("non-PayPay link refused", await a.is_visible("#scSheet"))
        await a.fill("#scLink", LINK); await a.click("#scSend")
        check("sheet closes after sending", await wait_for(a, "document.getElementById('scSheet').classList.contains('hidden')", 5000))
        big = "!document.getElementById('scBig').classList.contains('hidden') && document.querySelector('#scBig .a').textContent === '¥500'"
        check("big support on host", await wait_for(host, big, 8000))
        check("big support on other viewer", await wait_for(bb, big, 8000))
        await host.wait_for_timeout(700)
        await host.screenshot(path=f"{SHOTS}/s0-host-support.png")
        await bb.screenshot(path=f"{SHOTS}/s1-viewer-support.png")
        check("support message shown", await bb.text_content("#scBig .b") == "応援してる")
        check("link not sent to other viewers", "abcDEF123456" not in await bb.content())
        check("support in chat list", await bb.evaluate("!!document.querySelector('#chat .chatmsg.sc')"))

        # コメントは消えずに残る（最初のコメントから20秒以上たっている）
        await bb.wait_for_timeout(max(0, 21 - (time.time() - t0)) * 1000)
        first = "[...document.querySelectorAll('#chat .chatmsg')].some(m => m.textContent.includes('がんばれ'))"
        check("first comment still shown after a while", await bb.evaluate(first), int(time.time() - t0))
        # あとから入った視聴者にも、これまでのコメントが出る
        c3 = await b.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2, is_mobile=True, has_touch=True)
        late = await c3.new_page(); late.on("pageerror", lambda e: errs.append("late: " + str(e)))
        await late.goto(link); await late.wait_for_timeout(500)
        await late.fill("#watchPass", PASS); await late.click("#camStartBtn")
        await wait_for(late, "!document.getElementById('chatBar').classList.contains('hidden')", 15000)
        check("late viewer sees earlier comments", await wait_for(late, first, 8000))
        check("late viewer sees host comment with host style", await late.evaluate("!!document.querySelector('#chat .chatmsg.host')"))
        check("late viewer: old support not shown big", await late.evaluate("document.getElementById('scBig').classList.contains('hidden')"))
        # コメントを非表示
        check("viewer: hide button shown", await bb.is_visible("#chatHide"))
        await bb.click("#chatHide")
        check("comments hidden", not await bb.is_visible("#chat"))
        check("button says 表示", (await bb.text_content("#chatHide .t")) == "コメントを表示")
        await a.wait_for_timeout(1600)
        await a.fill("#chatText", "見えてる？"); await a.click("#chatSend")
        check("unread count while hidden", await wait_for(bb, "document.getElementById('chatHideN').textContent === '1'", 8000))
        check("other viewer unaffected", await wait_for(late, "[...document.querySelectorAll('#chat .chatmsg')].some(m => m.textContent.includes('見えてる？'))", 8000) and await late.is_visible("#chat"))
        await bb.reload(); await bb.wait_for_timeout(500)
        await wait_for(bb, "!document.getElementById('chatBar').classList.contains('hidden')", 15000)
        check("hidden setting remembered", not await bb.is_visible("#chat"))
        await bb.click("#chatHide")
        check("comments shown again", await bb.is_visible("#chat") and await bb.text_content("#chatHideN") == "")
        check("host: hide button on live screen", await host.is_visible("#chatHide"))
        await host.click("#chatHide")
        check("host: comments hidden", not await host.is_visible("#chat"))
        await host.click("#chatHide")
        await bb.screenshot(path=f"{SHOTS}/c4-viewer-keep.png")

        # 配信者の一覧：リンク付きで残る、合計、受け取り済み
        await host.evaluate("document.getElementById('gear').click()"); await host.click("#liveBtn")
        check("host list shows no open-link button (the link goes to the admin page)", await host.evaluate("[...document.querySelectorAll('#scList .recv')].every(a => a.classList.contains('hidden') && !a.getAttribute('href'))"))
        check("host keeps no link on the device", LINK not in (await host.evaluate("localStorage.getItem('hct-sc-v1')") or ""))
        check("host total", await host.text_content("#scTotal") == "合計 ¥500（1件）")

        # 大きな金額：赤・大きく
        await host.click("#doneBtn")
        await a.wait_for_timeout(1600)
        await a.click("#scOpen"); await a.fill("#scAmount", "10000"); await a.fill("#scLink", LINK); await a.fill("#scText", "")
        await a.click("#scSend")
        big2 = "document.querySelector('#scBig .a').textContent === '¥10,000' && !document.getElementById('scBig').classList.contains('hidden')"
        check("¥10,000 shown after the first one", await wait_for(bb, big2, 20000))
        check("big style for ¥10,000", await bb.evaluate("document.getElementById('scBig').classList.contains('big')"))
        col = await bb.evaluate("(() => { const el = document.getElementById('scBig'), d = document.createElement('div'); d.style.background = getComputedStyle(el).getPropertyValue('--sc-b'); document.body.appendChild(d); const c = getComputedStyle(d).backgroundColor; d.remove(); return c; })()")
        check("red for ¥10,000", col == "rgb(230, 33, 23)", col)
        await bb.wait_for_timeout(900)
        await bb.screenshot(path=f"{SHOTS}/s2-viewer-big.png")

        await host.evaluate("document.getElementById('gear').click()"); await host.click("#liveBtn")
        await wait_for(host, "document.querySelectorAll('#scList .scitem').length === 2")
        check("host total 2", await host.text_content("#scTotal") == "合計 ¥10,500（2件）")
        await host.check("#scList .scitem:nth-child(2) input")
        await host.reload(); await host.wait_for_timeout(1200)
        await host.evaluate("document.body.classList.contains('edit') || document.getElementById('gear').click()")
        await host.click("#liveBtn")
        check("received mark kept after reload", await host.is_checked("#scList .scitem:nth-child(2) input")
              and await host.evaluate("document.querySelector('#scList .scitem:nth-child(2)').classList.contains('got')"))
        # 配信者が読み込み直しても、コメントは消えない（左下の欄に戻る）。そのあと入った視聴者にも届く
        check("host: comments kept after reload", await wait_for(host, "[...document.querySelectorAll('#chat .chatmsg')].some(m => m.textContent.includes('がんばれ')) && [...document.querySelectorAll('#chat .chatmsg')].some(m => m.textContent.includes('見えてる？')) && !!document.querySelector('#chat .chatmsg.host') && !!document.querySelector('#chat .chatmsg.sc')", 5000),
              await host.evaluate("[...document.querySelectorAll('#chat .chatmsg')].map(m => m.textContent).join(' | ')"))
        check("host: restored comments don't pop a big support card", await host.evaluate("document.getElementById('scBig').classList.contains('hidden')"))
        await host.fill("#inLivePass", PASS); await host.uncheck("#chkMic"); await host.click("#liveStart")
        await wait_for(host, "document.getElementById('liveStatus').textContent === '配信中'")
        c4 = await b.new_context(viewport={"width": 390, "height": 844})
        late2 = await c4.new_page(); late2.on("pageerror", lambda e: errs.append("late2: " + str(e)))
        await late2.goto(link); await late2.wait_for_timeout(500)
        await late2.fill("#watchPass", PASS); await late2.click("#camStartBtn")
        await wait_for(late2, "!document.getElementById('chatBar').classList.contains('hidden')", 15000)
        check("viewer joining after host reload still gets the earlier comments", await wait_for(late2, first, 8000))
        await host.screenshot(path=f"{SHOTS}/s3-host-list.png", full_page=True)
        await host.click("#scClear")
        check("records cleared", await host.text_content("#scTotal") == "まだありません")

        check("no page errors", not errs, errs)
        await b.close()
    if proc: proc.terminate()
    print(f"{sum(results)}/{len(results)} passed")
    sys.exit(0 if all(results) else 1)

asyncio.run(main())
