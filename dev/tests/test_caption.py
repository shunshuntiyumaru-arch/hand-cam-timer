"""字幕：配信者の声を文字にして視聴者に出す。
この環境では本物の音声認識が動かないので、SpeechRecognition を偽物に差し替えて、文字の流れ・オンオフ・ミュート・失敗したときの動きを確かめる。"""
import asyncio, json
from playwright.async_api import async_playwright
from test_live import ensure_signal_server, wait_for, URL, PASS

results = []
def check(name, cond, extra=""):
    results.append(bool(cond)); print(("PASS " if cond else "FAIL ") + name + (("  " + str(extra)) if extra else ""))

FAKE = """(() => {
  window.__recs = [];
  class R { constructor() { this.live = false; window.__recs.push(this); }
    start() { this.live = true; setTimeout(() => this.onstart && this.onstart(), 10); }
    abort() { this.end(); } stop() { this.end(); }
    end() { if (!this.live) return; this.live = false; setTimeout(() => this.onend && this.onend(), 10); }
    say(x, fin) { const r = [{ transcript: x }]; r.isFinal = !!fin; this.onresult({ resultIndex: 0, results: [r] }); }
    fail(c) { this.onerror({ error: c }); this.end(); } }
  window.SpeechRecognition = window.webkitSpeechRecognition = R;
  window.__on = () => window.__recs.filter(r => r.live);
  const g = navigator.mediaDevices.getUserMedia.bind(navigator.mediaDevices); window.__mics = [];
  navigator.mediaDevices.getUserMedia = async c => { const s = await g(c); window.__mics.push(...s.getAudioTracks()); return s; };
})();"""
CAP = "document.querySelector('#cap span').textContent"
SHOWN = "getComputedStyle(document.getElementById('cap')).display !== 'none'"

async def main():
    proc = ensure_signal_server()
    async with async_playwright() as p:
        b = await p.chromium.launch(executable_path="/usr/bin/google-chrome", args=[
            "--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream", "--autoplay-policy=no-user-gesture-required"])
        errs = []
        mk = lambda: b.new_context(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True, permissions=["camera", "microphone"])
        hc = await mk(); await hc.add_init_script(FAKE)
        h = await hc.new_page(); h.on("pageerror", lambda e: errs.append("host: " + str(e)))
        await h.goto(URL); await h.wait_for_timeout(1500)
        if not await h.evaluate("document.body.classList.contains('edit')"): await h.evaluate("document.getElementById('gear').click()")
        await h.click("#liveBtn"); await h.fill("#inLivePass", PASS)
        check("captions are off by default", not await h.is_checked("#chkCap"))
        await h.click("#liveStart"); await wait_for(h, "document.getElementById('liveStatus').textContent === '配信中'")
        check("no recognition while off", await h.evaluate("__recs.length") == 0)
        link = await h.input_value("#liveUrl")
        async def viewer():
            c = await mk(); v = await c.new_page(); v.on("pageerror", lambda e: errs.append("viewer: " + str(e)))
            await v.goto(link); await v.wait_for_timeout(500); await v.fill("#watchPass", PASS); await v.click("#camStartBtn")
            await wait_for(v, "document.body.classList.contains('chaton')"); return v
        v = await viewer()
        check("viewer has no caption button while off", not await v.is_visible("#capBtn"))
        await h.check("#chkCap")
        check("turning on starts one recognition in Japanese", await wait_for(h, "__on().length === 1 && __on()[0].lang === 'ja-JP'", 3000))
        check("viewer gets the caption button", await wait_for(v, "getComputedStyle(document.getElementById('capBtn')).display !== 'none'", 3000))
        await h.evaluate("__on()[0].say('今日は微分を')")
        check("interim text reaches the viewer", await wait_for(v, f"{CAP} === '今日は微分を' && {SHOWN}", 3000))
        await h.evaluate("__on()[0].say('今日は微分をやります', true)")
        check("final text replaces it", await wait_for(v, f"{CAP} === '今日は微分をやります'", 3000))
        await h.evaluate("__on()[0].say('<b>' + 'あ'.repeat(200))"); await v.wait_for_timeout(700)
        check("long text keeps only the end, no HTML", await v.evaluate(CAP) == "あ" * 40 and await v.evaluate("!document.querySelector('#cap b')"))
        await v.evaluate("1"); await v.screenshot(path="dev/tests/shots/cap-viewer.png")
        box = await v.evaluate("""() => { const r = i => document.getElementById(i).getBoundingClientRect(); return [r('cap').bottom, r('chatBar').top, r('chat').bottom, r('cap').top, r('capBtn').top, r('chatHide').bottom]; }""")
        check("caption does not overlap chat, input bar, buttons", box[0] <= box[1] and box[2] <= box[3] and box[4] >= box[5], box)
        await v.click("#capBtn")
        check("viewer can hide captions", not await v.evaluate(SHOWN) and await v.text_content("#capBtn") == "字幕を出す")
        v2 = await viewer()
        check("late viewer sees captions regardless of the other's choice", await v2.is_visible("#capBtn"))
        await h.evaluate("__on()[0].say('二人目', true)")
        check("only the one who hid them does not see", await wait_for(v2, f"{CAP}.includes('二人目') && {SHOWN}", 3000) and not await v.evaluate(SHOWN))
        await v.reload(); await wait_for(v, "document.body.classList.contains('chaton')")
        check("the choice survives a reload", await v.evaluate("document.body.classList.contains('capoff')"))
        await v.click("#capBtn")
        await h.evaluate("document.getElementById('gear') && document.getElementById('closeBtn') && document.getElementById('closeBtn').click()")
        await h.evaluate("document.body.classList.contains('edit') && document.getElementById('doneBtn') && document.getElementById('doneBtn').click()"); await h.wait_for_timeout(500)
        await h.evaluate("__on()[0].say('この問題は判別式を使って場合分けしていきますそれから図を書いて確かめます', true)"); await h.wait_for_timeout(600)
        await h.screenshot(path="dev/tests/shots/cap-host.png")
        hb = await h.evaluate("""() => { const r = i => document.getElementById(i).getBoundingClientRect(); return [r('cap').right, r('gear').left, r('cap').top, r('chat').bottom, r('cap').height]; }""")
        check("host: caption clear of the gear and the comments", hb[4] > 0 and hb[0] <= hb[1] and hb[2] >= hb[3], hb)
        n = await h.evaluate("__recs.length"); await h.evaluate("__on()[0].end()")
        check("restarts when the browser ends it", await wait_for(h, f"__recs.length === {n + 1} && __on().length === 1", 4000))
        check("caption disappears after silence", await wait_for(v2, f"!({SHOWN})", 9000))
        if not await h.evaluate("document.body.classList.contains('edit')"): await h.evaluate("document.getElementById('gear').click()"); await h.click("#liveBtn")
        await h.check("#chkMicMute"); await h.wait_for_timeout(1500)
        check("muted mic stops recognition", await h.evaluate("__on().length") == 0)
        await h.uncheck("#chkMicMute")
        check("unmuting resumes", await wait_for(h, "__on().length === 1", 3000))
        # 配信の声が止まったら、字幕をやめて声を戻す
        m = await h.evaluate("__mics.length")
        await h.evaluate("(() => { const t = __mics[__mics.length - 1]; t.stop(); t.dispatchEvent(new Event('ended')); })()")
        check("voice lost: captions give way and the mic comes back", await wait_for(h, f"__mics.length === {m + 1} && __mics[{m}].readyState === 'live' && __on().length === 0", 8000))
        check("host is told why", "声が止まった" in await h.text_content("#capState"))
        check("viewer's caption button goes away", await wait_for(v2, "getComputedStyle(document.getElementById('capBtn')).display === 'none'", 3000))
        await h.uncheck("#chkCap"); await h.check("#chkCap")
        check("can try again", await wait_for(h, "__on().length === 1", 3000))
        await h.evaluate("__on()[0].fail('not-allowed')"); await h.wait_for_timeout(1500)
        check("permission refused: explained, no endless retry", "許可されていません" in await h.text_content("#capState") and await h.evaluate("__on().length") == 0)
        await h.uncheck("#chkCap"); await h.check("#chkCap"); await wait_for(h, "__on().length === 1", 3000)
        h.on("dialog", lambda d: asyncio.ensure_future(d.accept()))
        await h.click("#liveStop"); await h.wait_for_timeout(1000)
        check("stopping the live stops recognition", await h.evaluate("__on().length") == 0)
        # 対応していないブラウザ
        c = await mk(); await c.add_init_script("delete window.SpeechRecognition; delete window.webkitSpeechRecognition; Object.defineProperty(window,'webkitSpeechRecognition',{value:undefined})")
        u = await c.new_page(); u.on("pageerror", lambda e: errs.append("unsupported: " + str(e))); await u.goto(URL); await u.wait_for_timeout(1200)
        if not await u.evaluate("document.body.classList.contains('edit')"): await u.evaluate("document.getElementById('gear').click()")
        await u.click("#liveBtn"); await u.check("#chkCap")
        check("unsupported browser is told so", "対応していません" in await u.text_content("#capState"))
        check("no page errors", not errs, errs)
        await b.close()
    if proc: proc.terminate()
    print(f"\n{sum(results)}/{len(results)} passed")
asyncio.run(main())
