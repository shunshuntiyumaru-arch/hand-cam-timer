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
  const cb = B.createBufferSource; A.createBufferSource = function () { const n = cb.call(this), st = n.start; n.start = function (...a) { const d = n.buffer.getChannelData(0); let p = 0, z = 0;
      for (let i = 0; i < d.length; i++) { p = Math.max(p, Math.abs(d[i])); if (i && d[i-1] < 0 && d[i] >= 0) z++; } let i0 = 0; while (i0 < d.length && Math.abs(d[i0]) < .02) i0++;
      __play.push({ k: 'buf', sec: n.buffer.duration, f: z / n.buffer.duration, peak: p, lead: i0 / n.buffer.sampleRate, tail: Math.abs(d[d.length - 1]) }); return st.apply(n, a); }; return n; };
  const co = B.createOscillator; A.createOscillator = function () { __play.push({ k: 'osc' }); return co.call(this); };
})();"""

def tone(path):                                        # 0.5秒の無音 → 440Hz を4秒（小さめの音量）
    with wave.open(path, "wb") as w:
        w.setnchannels(2); w.setsampwidth(2); w.setframerate(44100)
        w.writeframes(b"".join(struct.pack("<hh", *([0 if i < 22050 else int(6000 * math.sin(2 * math.pi * 440 * i / 44100))] * 2)) for i in range(int(44100 * 4.5))))

async def main():
    proc = ensure_signal_server(); tmp = tempfile.mkdtemp()
    wav, mp3, m4a, bad, silent = [os.path.join(tmp, x) for x in ("tone.wav", "テスト音.mp3", "tone.m4a", "bad.mp3", "silent.wav")]
    tone(wav); open(bad, "wb").write(b"not audio" * 100)
    for a in (["-i", wav, mp3], ["-i", wav, m4a], ["-f", "lavfi", "-i", "anullsrc", "-t", "1", silent]): subprocess.run(["ffmpeg", "-y", "-loglevel", "error", *a], check=True)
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
        for f, label in ((wav, "wav"), (mp3, "mp3")):
            await h.set_input_files("#gsndIn", f); await wait_for(h, f"document.getElementById('gsndName').textContent.includes('{os.path.basename(f)}')", 8000); await h.wait_for_timeout(800)
            await clear(); await give(); r = await played()
            ok = lambda x: len(x) == 1 and x[0]["k"] == "buf" and abs(x[0]["sec"] - 2) < .05 and abs(x[0]["f"] - 440) < 8 and x[0]["lead"] < .03 and .8 < x[0]["peak"] < .95 and x[0]["tail"] < .01
            check(f"chosen {label}: same 2s sound on all, silence trimmed, volume evened", all(ok(x) for x in r.values()), r["other viewer"])
        d = await viewer("じろう"); pages["late viewer"] = d; await d.wait_for_timeout(800)
        await clear(); await give(); r = await played()
        check("late viewer also has the chosen sound", all(len(x) == 1 and x[0]["k"] == "buf" for x in r.values()), {k: len(x) for k, x in r.items()})
        for f, label in ((bad, "broken file"), (silent, "silent file")):
            await h.set_input_files("#gsndIn", f); await h.wait_for_timeout(700)
            check(f"{label}: refused, keeps the previous sound", "使えませんでした" in await h.text_content("#toast") and "テスト音.mp3" in await h.text_content("#gsndName"))
        await clear(); await a.tap("#giftOpen")
        for _ in range(8): await a.tap("#giftGrid [data-g=rose]")
        await a.wait_for_timeout(700); r = await played()
        check("rapid gifts: at most 4 sounds overlap", all(1 <= len(x) <= 4 for x in r.values()), {k: len(x) for k, x in r.items()})
        await a.tap("#giftClose"); await h.wait_for_timeout(3000)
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
