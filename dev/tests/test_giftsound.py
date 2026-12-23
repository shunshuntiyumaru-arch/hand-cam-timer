"""ギフトの音：ギフトが届いたら、配信者と視聴者の全員の端末で同じ音が鳴る。
実際に耳で聞く代わりに、AudioContext の start() を記録して、どの音がいつ鳴ったかを確かめる。"""
import asyncio, math, os, struct, subprocess, tempfile, wave
from playwright.async_api import async_playwright
from test_live import ensure_signal_server, wait_for, URL, PASS

results = []
def check(name, cond, extra=""):
    results.append(bool(cond)); print(("PASS " if cond else "FAIL ") + name + (("  " + str(extra)) if extra else ""))

HOOK = """(() => {
  window.__play = [];                                  // {k:'buf'|'osc', sec, f, peak}
  const A = AudioContext.prototype, B = BaseAudioContext.prototype;
  const cb = B.createBufferSource; A.createBufferSource = function () { const n = cb.call(this), st = n.start; n.start = (...a) => { const d = n.buffer.getChannelData(0); let p = 0, z = 0;
      let i0 = 0, i1 = d.length - 1; while (i0 < i1 && Math.abs(d[i0]) < .02) i0++; while (i1 > i0 && Math.abs(d[i1]) < .02) i1--;
      for (let i = 0; i < d.length; i++) { p = Math.max(p, Math.abs(d[i])); if (i > i0 && i <= i1 && d[i-1] < 0 && d[i] >= 0) z++; }
      __play.push({ k: 'buf', at: this.currentTime, sec: n.buffer.duration, f: z / ((i1 - i0) / n.buffer.sampleRate), peak: p, lead: i0 / n.buffer.sampleRate }); return st.apply(n, a); }; return n; };
  // 実際に出ている音の大きさ [時刻, 大きさ] を記録する
  window.__lev = []; const cn = AudioNode.prototype.connect;
  AudioNode.prototype.connect = function (d, ...r) { if (d === this.context.destination && this.context instanceof AudioContext && !this.__m) { this.__m = 1; const c = this.context, s = c.createScriptProcessor(512, 1, 1);
      s.onaudioprocess = e => { const x = e.inputBuffer.getChannelData(0); let p = 0; for (const y of x) p = Math.max(p, Math.abs(y)); __lev.push([e.playbackTime, p]); }; cn.call(this, s); cn.call(s, c.destination); } return cn.call(this, d, ...r); };
  const co = B.createOscillator; A.createOscillator = function () { __play.push({ k: 'osc' }); return co.call(this); };
})();"""

def tone(path, lead=.3, sec=2.0):                      # 無音 → 440Hz（小さめの音量）
    with wave.open(path, "wb") as w:
        w.setnchannels(2); w.setsampwidth(2); w.setframerate(44100)
        w.writeframes(b"".join(struct.pack("<hh", *([0 if i < 44100 * lead else int(6000 * math.sin(2 * math.pi * 440 * i / 44100))] * 2)) for i in range(int(44100 * (lead + sec)))))

async def main():
    proc = ensure_signal_server(); tmp = tempfile.mkdtemp()
    P = lambda x: os.path.join(tmp, x)
    wav, mp3, mp4, mov, bad, silent, mute, long = [P(x) for x in ("tone.wav", "テスト音.mp3", "動画.mp4", "IMG_0001.MOV", "bad.mp3", "silent.wav", "音なし.mp4", "長い.mp4")]
    tone(wav); tone(P("even.wav"), 0, 2); tone(P("12s.wav"), 0, 12); tone(P("6s.wav"), 0, 6); open(bad, "wb").write(b"not audio" * 100)
    vid = ["-f", "lavfi", "-i", "testsrc=size=320x240:rate=30"]; enc = ["-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest"]
    for a in (["-i", wav, mp3], ["-f", "lavfi", "-i", "anullsrc", "-t", "1", silent], [*vid, "-i", wav, *enc, mp4], [*vid, "-i", P("even.wav"), *enc, "-f", "mov", mov],
              [*vid, "-t", "2", "-c:v", "libx264", "-pix_fmt", "yuv420p", mute], [*vid, "-i", P("12s.wav"), *enc, long]): subprocess.run(["ffmpeg", "-y", "-loglevel", "error", *a], check=True)
    async with async_playwright() as p:
        b = await p.chromium.launch(executable_path="/usr/bin/google-chrome", args=["--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream"])
        errs = []
        async def mk():
            c = await b.new_context(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True, permissions=["camera", "microphone"])
            await c.add_init_script(HOOK); pg = await c.new_page(); pg.on("pageerror", lambda e: errs.append(str(e))); return pg
        h = await mk(); await h.goto(URL); await h.wait_for_timeout(1500)
        async def panel():
            if not await h.evaluate("document.body.classList.contains('edit')"): await h.evaluate("document.getElementById('gear').click()")
            await h.click("#liveBtn")
        await panel(); await h.fill("#inLivePass", PASS); await h.uncheck("#chkMic"); await h.click("#liveStart")
        await wait_for(h, "document.getElementById('liveStatus').textContent === '配信中'"); link = await h.input_value("#liveUrl")
        ON = "!document.getElementById('chatBar').classList.contains('hidden')"
        async def viewer(name):
            v = await mk(); await v.goto(link); await v.wait_for_timeout(400); await v.evaluate(f"localStorage.setItem('hct-chatname-v1','{name}')"); await v.reload()
            await v.wait_for_timeout(400); await v.fill("#watchPass", PASS); await v.tap("#camStartBtn"); await wait_for(v, ON); return v
        a = await viewer("たろう"); c = await viewer("はなこ")
        vid = await a.evaluate("localStorage.getItem('hct-vid-v1')"); await h.evaluate("v => localStorage.setItem('hct-coins-v1', JSON.stringify({[v]: {n: 100000, name: 'たろう'}}))", vid)
        await a.reload(); await wait_for(a, ON); await wait_for(a, "document.getElementById('coinN').textContent !== ''")
        pages = {"host": h, "sender": a, "other viewer": c}
        async def clear():
            for q in pages.values(): await q.evaluate("__play.length = 0")
        async def give(g="rose"):
            await a.tap("#giftOpen"); await a.tap(f"#giftGrid [data-g={g}]"); await a.wait_for_timeout(900)
            if await a.is_visible("#giftClose"): await a.tap("#giftClose")
        async def played(): return {k: await q.evaluate("__play") for k, q in pages.items()}
        check("gift sound on by default", await h.is_checked("#chkGsnd") or await h.evaluate("document.getElementById('chkGsnd').checked"))
        await clear(); await give(); r = await played()
        check("built-in sound plays once for everyone (no extra chime)", all(len(x) == 4 and all(y["k"] == "osc" for y in x) for x in r.values()), {k: len(x) for k, x in r.items()})
        await panel(); await h.click("#gsndBox summary")
        # 動画（mp4・mov）は音だけを取り出す。切らず、先頭の無音もそのまま、全部流す。最後に選んだ mp3 をこのあとも使う
        PLAIN = """(() => { window.__dec = BaseAudioContext.prototype.decodeAudioData; })()"""
        NOVIDEO = """(() => { BaseAudioContext.prototype.decodeAudioData = function (b, ...a) { const u = new Uint8Array(b); window.__adts = window.__adts || (u[0] === 255 && u[1] === 241); return String.fromCharCode(...u.slice(4, 8)) === 'ftyp' ? Promise.reject(new Error('no video')) : __dec.call(this, b, ...a); }; })()"""
        await h.evaluate(PLAIN)
        for f, label, lead, sec in ((wav, "wav", .3, 2.3), (mp4, "video mp4", .3, 2.3), (mov, "iPhone-style mov", 0, 2.0), (mp4, "video mp4, browser that cannot read video", .3, 2.3), (mov, "mov, browser that cannot read video", 0, 2.0), (mp3, "mp3", .3, 2.3)):
            own = "cannot" in label
            await h.evaluate('window.__adts = false')
            if own: await h.evaluate(NOVIDEO)
            await h.evaluate("document.getElementById('gsndName').textContent = ''"); await h.set_input_files("#gsndIn", f); await wait_for(h, f"document.getElementById('gsndName').textContent.includes('{os.path.basename(f)}')", 8000); await h.wait_for_timeout(500)
            used = await h.evaluate("window.__adts"); await h.evaluate("(() => { BaseAudioContext.prototype.decodeAudioData = __dec; })()")
            await clear(); await give(); r = await played()
            ok = lambda x: len(x) == 1 and x[0]["k"] == "buf" and abs(x[0]["sec"] - sec) < .12 and abs(x[0]["f"] - 440) < 8 and abs(x[0]["lead"] - lead) < .08 and .8 < x[0]["peak"] < .95
            check(f"{label}: whole sound on all, nothing trimmed, volume evened", all(ok(x) for x in r.values()) and (used or not own), r["other viewer"])
        # 終わりの0.5秒ほどが小さくなって消えるか、実際に出ている音で測る（配信者と視聴者）
        await h.set_input_files("#gsndIn", mov); await wait_for(h, "document.getElementById('gsndName').textContent.includes('IMG_0001')", 8000); await h.wait_for_timeout(800)
        for q in (h, c): await q.evaluate("__lev.length = 0")
        await give(); await c.wait_for_timeout(2500)
        for who, q in (("host", h), ("viewer", c)):
            # 鳴り始めは演出の描画で記録の時刻がずれるので、音が消えた瞬間を 0 として、そこからさかのぼって見る
            L = await q.evaluate("(() => { const on = __lev.filter(x => x[1] > .01), e = on.length ? on[on.length - 1][0] : 0; return __lev.map(x => [x[0] - e, x[1]]); })()")
            at = lambda a, b: max([y for t, y in L if a <= t < b] or [-1])
            v = [round(at(a, b), 2) for a, b in ((-1.5, -1.2), (-.65, -.53), (-.27, -.23), (-.1, -.06), (.03, .5))]
            check(f"{who}: full volume, then the last 0.5s fades to nothing", v[0] > .6 and abs(v[1] - v[0]) < .06 and .35 * v[0] < v[2] < .65 * v[0] and 0 <= v[3] < .3 * v[0] and 0 <= v[4] < .02, v)
        await h.set_input_files("#gsndIn", long); await wait_for(h, "document.getElementById('gsndName').textContent.includes('長い')", 8000)
        told = await wait_for(h, "document.getElementById('toast').textContent.includes('最初の10秒だけ')", 4000); await h.wait_for_timeout(500); await clear(); await give(); r = await played()
        whole = lambda x, sec: len(x) == 1 and x[0]["k"] == "buf" and abs(x[0]["sec"] - sec) < .05 and abs(x[0]["f"] - 440) < 8 and .8 < x[0]["peak"] < .95
        check("12s video: uses the first 10s and says so", told and all(whole(x, 10) for x in r.values()), (told, r))
        await h.wait_for_timeout(9500); await h.set_input_files("#gsndIn", P("6s.wav")); await wait_for(h, "document.getElementById('gsndName').textContent.includes('6s.wav')", 8000); await h.wait_for_timeout(300)
        told = "だけを使います" in await h.text_content("#toast"); await h.wait_for_timeout(500); await clear(); await give(); r = await played()
        check("6s sound: plays whole, not cut", not told and all(whole(x, 6) for x in r.values()), r["other viewer"])
        # 4秒を超える音は圧縮する。大きさが上限（200KB）に収まり、元の音との差が小さいこと（音の高さが変わり続ける和音で測る）
        q = await h.evaluate("""async () => {
          const R = 24000, N = R * 10, x = new Float32Array(N), v = new DataView(new ArrayBuffer(44 + N * 2)); let a = 0, c = 0;
          for (let i = 0; i < N; i++) { a += 2 * Math.PI * (200 + 1800 * i / N) / R; c += 2 * Math.PI * 330 / R; x[i] = (.5 * Math.sin(a) + .3 * Math.sin(c)) * (.4 + .6 * Math.abs(Math.sin(i / 3000))); v.setInt16(44 + i * 2, x[i] * 32767, true); }
          [[0, 0x52494646], [8, 0x57415645], [12, 0x666d7420], [36, 0x64617461]].forEach(([o, t]) => v.setUint32(o, t)); v.setUint32(4, 36 + N * 2, true); v.setUint32(16, 16, true); v.setUint16(20, 1, true); v.setUint16(22, 1, true); v.setUint32(24, R, true); v.setUint32(28, R * 2, true); v.setUint16(32, 2, true); v.setUint16(34, 16, true); v.setUint32(40, N * 2, true);
          const g = await import('./giftsound.js?v=2'), r = await g.make(new Blob([v.buffer])), y = g.unpack(r.wav).getChannelData(0); let xy = 0, xx = 0, e = 0, p = 0;
          for (let i = 0; i < N; i++) { xy += x[i] * y[i]; xx += x[i] * x[i]; } const k = xy / xx;
          for (let i = 0; i < N; i++) { e += (y[i] - k * x[i]) ** 2; p += (k * x[i]) ** 2; } return { size: r.wav.byteLength, len: y.length / R, snr: Math.round(10 * Math.log10(p / e)) }; }""")
        check("10s fits the 200KB limit and stays close to the original", q["size"] < 200000 and q["len"] == 10 and q["snr"] > 25, q)
        await h.wait_for_timeout(5000)
        await h.set_input_files("#gsndIn", mp3); await wait_for(h, "document.getElementById('gsndName').textContent.includes('テスト音')", 8000); await h.wait_for_timeout(4000)
        d = await viewer("じろう"); pages["late viewer"] = d; await d.wait_for_timeout(800)
        await clear(); await give(); r = await played()
        check("late viewer also has the chosen sound", all(len(x) == 1 and x[0]["k"] == "buf" for x in r.values()), {k: len(x) for k, x in r.items()})
        for f, label, why in ((bad, "broken file", "取り出せませんでした"), (silent, "silent file", "音が入っていません"), (mute, "video without sound", "音が入っていません")):
            await h.set_input_files("#gsndIn", f); await h.wait_for_timeout(700)
            check(f"{label}: refused, keeps the previous sound", why in await h.text_content("#toast") and "テスト音.mp3" in await h.text_content("#gsndName"))
        await clear(); await a.tap("#giftOpen")
        for _ in range(8): await a.tap("#giftGrid [data-g=rose]")
        await a.wait_for_timeout(700); r = await played()
        most = {k: max(sum(1 for y in x if y["at"] <= z["at"] < y["at"] + y["sec"]) for z in x) if x else 0 for k, x in r.items()}
        check("rapid gifts: at most 4 sounds overlap", all(2 <= n <= 4 for n in most.values()), most)
        await a.tap("#giftClose"); await h.wait_for_timeout(3000)
        await h.check("#chkGsndMe"); await clear(); await give(); r = await played()
        check("muted for the host only: viewers hear it, host hears nothing (no chime either)", len(r["host"]) == 0 and len(r["sender"]) == 1 and len(r["other viewer"]) == 1, {k: len(x) for k, x in r.items()})
        check("mute choice is saved", await h.evaluate("Object.values(localStorage).some(v => v.includes('\"gsndMute\":true'))"))
        await h.uncheck("#chkGsndMe")
        await h.uncheck("#chkGsnd"); await h.wait_for_timeout(500); await clear(); await give(); r = await played()
        check("off: viewers silent, host falls back to the normal chime", len(r["sender"]) == 0 and len(r["other viewer"]) == 0 and len(r["host"]) == 2 and r["host"][0]["k"] == "osc", {k: len(x) for k, x in r.items()})
        await clear(); await h.click("#gsndTry"); await h.wait_for_timeout(500)
        check("preview plays even when off, only on the host", len((await played())["host"]) == 1 and len((await played())["sender"]) == 0)
        await h.check("#chkGsnd"); await h.wait_for_timeout(300)
        # 視聴者が画面に触れていない（自動でつながった）ときは鳴らさず、触れたあとにまとめて鳴ることもない
        await c.reload(); await wait_for(c, ON); await c.wait_for_timeout(800); await clear(); await give()
        n0 = len((await played())["other viewer"]); await c.mouse.click(200, 400); await c.wait_for_timeout(500); n1 = len((await played())["other viewer"])
        await give(); n2 = len((await played())["other viewer"])
        check("untouched viewer: silent, no backlog after touching, then plays", (n0, n1, n2) == (0, 0, 1), (n0, n1, n2))
        await h.reload(); await h.wait_for_timeout(1500)
        check("chosen sound kept after the host reloads", "テスト音.mp3" in await h.text_content("#gsndName"))
        await panel(); await h.evaluate("document.getElementById('gsndBox').open = true"); await h.screenshot(path="dev/tests/shots/gsnd-host.png")
        await h.click("#gsndReset"); check("can go back to the first sound", "最初の音" in await h.text_content("#gsndName"))
        check("no page errors", not errs, errs)
        await b.close()
    if proc: proc.terminate()
    print(f"\n{sum(results)}/{len(results)} passed")
if __name__ == "__main__": asyncio.run(main())
