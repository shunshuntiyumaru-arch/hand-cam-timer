"""配信の声：視聴者に届くかを、iPhone で起こりうる3つの場面で確かめる。
1. 声が映像より後から足される（Safari で起こりうる順番）→ 後から来た声でも音が出ること
2. 音ありの自動再生が止められる（iPhone の Safari の決まり）→「タップで音を出す」が出て、押すと音が出ること
3. 配信中にマイクが止まる → 配信画面に知らせが出て、「マイクをつなぎ直す」で直ること
4. イヤホンなのに本体のスピーカーから出る対策 → iPhone にだけある navigator.audioSession を偽物で置き、指定の順番を確かめる（実際の出口は確かめられない）
待ち合わせサーバーは test_live.py と同じく手元で動かす。"""
import asyncio
from playwright.async_api import async_playwright
from test_live import ensure_signal_server, wait_for, URL, PASS

results = []
def check(name, cond, extra=""):
    results.append(bool(cond))
    print(("PASS " if cond else "FAIL ") + name + (("  " + str(extra)) if extra else ""))

# 受け取った声のトラックを、映像より0.6秒遅れて同じストリームに足す（PeerJS には2回目の 'stream' として届く）
LATE_AUDIO = """(() => {
  const P = RTCPeerConnection.prototype, desc = Object.getOwnPropertyDescriptor(P, 'ontrack');
  Object.defineProperty(P, 'ontrack', { configurable: true, get() { return desc.get.call(this); }, set(h) {
    const pc = this; let ms = null;
    desc.set.call(this, h && (e => {
      ms = ms || new MediaStream();
      const go = () => { ms.addTrack(e.track); h({ track: e.track, streams: [ms], receiver: e.receiver, transceiver: e.transceiver }); };
      window.__late = (window.__late || 0) + 1;
      if (e.track.kind === 'audio') setTimeout(go, 600); else go();
    }));
  }});
})();"""
# 指で押した直後でなければ、音ありの再生を断る（iPhone の Safari と同じ決まり）
BLOCK_AUTOPLAY = """(() => {
  let gest = 0;
  addEventListener('click', e => { if (e.target.id !== 'camStartBtn') gest = Date.now(); }, true);   // 「視聴を始める」から映像が届くまでは間があくので、それ以外の操作だけを指の操作とみなす
  const play = HTMLMediaElement.prototype.play;
  HTMLMediaElement.prototype.play = function () {
    if (!this.muted && Date.now() - gest > 1000) { this.pause(); return Promise.reject(new DOMException('blocked', 'NotAllowedError')); }
    return play.call(this);
  };
})();"""
# 配信する側：マイクのトラックを覚えておき、テストから止められるようにする
GRAB_MIC = """(() => {
  window.__mics = [];
  const g = navigator.mediaDevices.getUserMedia.bind(navigator.mediaDevices);
  navigator.mediaDevices.getUserMedia = async c => { const s = await g(c); window.__mics.push(...s.getAudioTracks()); return s; };
})();"""

# 音の使い方の指定（iPhone の Safari の navigator.audioSession）と、マイクを取った順番を記録する
SESSION = """(() => {
  window.__as = []; let t = 'auto';
  Object.defineProperty(navigator, 'audioSession', { configurable: true, value: { get type() { return t; }, set type(x) { t = x; __as.push(x); } } });
  if (navigator.mediaDevices) { const g = navigator.mediaDevices.getUserMedia.bind(navigator.mediaDevices);
    navigator.mediaDevices.getUserMedia = async c => { const s = await g(c); if (c.audio) __as.push('MIC'); return s; };
    const e = navigator.mediaDevices.enumerateDevices.bind(navigator.mediaDevices);
    navigator.mediaDevices.enumerateDevices = async () => [...await e(), ...(window.__ear ? [{ kind: 'audioinput', deviceId: 'ear', label: 'AirPods' }] : [])]; }
})();"""

async def main():
    proc = ensure_signal_server()
    async with async_playwright() as p:
        b = await p.chromium.launch(executable_path="/usr/bin/google-chrome", args=[
            "--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream", "--autoplay-policy=no-user-gesture-required"])
        errs = []
        hctx = await b.new_context(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True,
                                   permissions=["camera", "microphone"])
        await hctx.add_init_script(GRAB_MIC); await hctx.add_init_script(SESSION)
        host = await hctx.new_page(); host.on("pageerror", lambda e: errs.append("host: " + str(e)))
        await host.goto(URL); await host.wait_for_timeout(1500)
        if not await host.evaluate("document.body.classList.contains('edit')"):
            await host.evaluate("document.getElementById('gear').click()")
        await host.click("#liveBtn")
        await host.fill("#inLivePass", PASS)
        await host.click("#liveStart")
        check("host on air", await wait_for(host, "document.getElementById('liveStatus').textContent === '配信中'"))
        a = await host.evaluate("__as")
        check("route: host asks auto, takes the mic, then play-and-record", a == ["auto", "MIC", "play-and-record"], a)
        check("no mic warning while mic works", not await host.is_visible("#micWarn"))
        link = await host.input_value("#liveUrl")

        async def viewer(script, tag, after=None):
            c = await b.new_context(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True)
            if script: await c.add_init_script(script)
            v = await c.new_page(); v.on("pageerror", lambda e: errs.append(tag + ": " + str(e)))
            await v.goto(link); await v.wait_for_timeout(500)
            if after: await v.evaluate(after)      # 配信の部品（PeerJS）が読み込まれた後に差し込む
            await v.fill("#watchPass", PASS); await v.click("#camStartBtn")
            return v

        # 1. 声が後から届く
        v1 = await viewer(None, "late", LATE_AUDIO)
        check("late: video arrives", await wait_for(v1, "document.getElementById('video').videoWidth > 0"))
        ok = await wait_for(v1, "(() => { const v = document.getElementById('video'); return v.srcObject && v.srcObject.getAudioTracks().length === 1 && !v.muted && !v.paused; })()", 8000)
        check("late: sound on after audio arrives later", ok,
              await v1.evaluate("(() => { const v = document.getElementById('video'); return {a: v.srcObject && v.srcObject.getAudioTracks().length, muted: v.muted, paused: v.paused}; })()"))
        check("late: test hook used (audio came 0.6s after video)", await v1.evaluate("window.__late") == 2, await v1.evaluate("window.__late"))
        check("late: no sound button needed", not await v1.is_visible("#soundBtn"))

        # 2. 音ありの自動再生が止められる
        await v1.context.close()
        v2 = await viewer(BLOCK_AUTOPLAY, "blocked")
        check("blocked: video arrives", await wait_for(v2, "document.getElementById('video').videoWidth > 0"))
        check("blocked: sound button shown", await wait_for(v2, "!document.getElementById('soundBtn').classList.contains('hidden')", 8000))
        check("blocked: video still plays (muted)", await v2.evaluate("(() => { const v = document.getElementById('video'); return v.muted && !v.paused; })()"))
        await v2.mouse.click(60, 250)                    # ボタン以外の場所を触っても音が出る
        ok = await wait_for(v2, "(() => { const v = document.getElementById('video'); return !v.muted && !v.paused; })()", 5000)
        check("blocked: tap anywhere turns sound on", ok)
        check("blocked: button hides", not await v2.is_visible("#soundBtn"))
        # ボタンを押しても音が出る（いったん音なしに戻して確かめる）
        await v2.evaluate("document.getElementById('video').muted = true; document.getElementById('soundBtn').classList.remove('hidden')")
        await v2.click("#soundBtn", force=True)          # ボタンは脈打つ動きがあるので、止まるのを待たずに押す
        check("blocked: sound button turns sound on", await wait_for(v2, "(() => { const v = document.getElementById('video'); return !v.muted && !v.paused; })()", 5000))

        # 3. 配信中にマイクが止まる
        n0 = await host.evaluate("window.__mics.length")
        await host.evaluate("(() => { const t = window.__mics[window.__mics.length - 1]; t.stop(); t.dispatchEvent(new Event('ended')); })()")
        await host.wait_for_timeout(300)
        check("mic stop: warning shown", await host.is_visible("#micWarn"), await host.text_content("#micWarnText"))
        await host.click("#micRetry")
        ok = await wait_for(host, "document.getElementById('micWarn').classList.contains('hidden')", 5000)
        check("mic stop: retry clears warning", ok)
        check("mic stop: new mic taken", await host.evaluate("window.__mics.length") == n0 + 1)
        await host.wait_for_timeout(1500)
        stats = await v2.evaluate("""async () => {
            const v = document.getElementById('video'); const t = v.srcObject.getAudioTracks()[0];
            return { state: t.readyState, muted: v.muted };
        }""")
        check("mic stop: viewer audio track still live", stats["state"] == "live", stats)
        # 4. 音の出口
        CH = "(() => { __as.length = 0; navigator.mediaDevices.dispatchEvent(new Event('devicechange')); })()"
        await host.evaluate(CH); await host.wait_for_timeout(900)
        check("route: nothing done when the devices are the same", await host.evaluate("__as") == [], await host.evaluate("__as"))
        await host.evaluate("window.__ear = true"); await host.evaluate(CH); await host.wait_for_timeout(900)
        a = await host.evaluate("__as")
        check("route: earphones connected while live -> asked again, mic kept", a == ["auto", "play-and-record"] and await host.is_hidden("#micWarn"), a)
        v3 = await viewer(SESSION, "session")
        check("route: viewer is 'playback' before any touch, never takes a mic", (await v3.evaluate("__as"))[:1] == ["playback"] and set(await v3.evaluate("__as")) == {"playback"}, await v3.evaluate("__as"))
        await wait_for(v3, "document.getElementById('video').videoWidth > 0")
        host.once("dialog", lambda d: asyncio.ensure_future(d.accept())); await host.evaluate("__as.length = 0"); await host.evaluate("document.getElementById('liveStop').click()"); await host.wait_for_timeout(500)
        a = await host.evaluate("__as")
        check("route: back to normal after the live ends", a == ["playback", "auto"], a)
        check("no page errors", not errs, errs)
        await b.close()
    if proc: proc.terminate()
    print(f"{sum(results)}/{len(results)} passed")

if __name__ == "__main__":
    asyncio.run(main())
