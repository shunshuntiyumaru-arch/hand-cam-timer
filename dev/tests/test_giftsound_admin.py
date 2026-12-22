"""ギフトの音を管理サイトから決める：ギフトごとの標準（Firestore。全配信でずっと効く）と、配信者ごとの個別。
Firebase エミュレーター（ルールは dev/firebase/firestore.rules）を使う。鳴った音は test_giftsound.py と同じく高さ（Hz）で見分ける"""
import asyncio, base64, math, os, struct, tempfile, wave
from playwright.async_api import async_playwright
from test_live import ensure_signal_server, wait_for, PASS
from test_admin import ensure_emulators, clear_emulators, fs_call, panel, URL, ADMIN
from test_giftsound import HOOK

results = []
def check(name, cond, extra=""):
    results.append(bool(cond)); print(("PASS " if cond else "FAIL ") + name + (("  " + str(extra)) if extra else ""))
def tone(path, f, sec=2):
    with wave.open(path, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(24000)
        w.writeframes(b"".join(struct.pack("<h", int(9000 * math.sin(2 * math.pi * f * i / 24000))) for i in range(24000 * sec)))
SND = "__play.map(x => x.k === 'osc' ? 'osc' : Math.round(x.f / 10) * 10)"
BUILTIN = ["osc"] * 4

async def main():
    proc = ensure_signal_server(); eproc = ensure_emulators(); clear_emulators(); tmp = tempfile.mkdtemp()
    F = {}
    for f in (300, 500, 700, 900): F[f] = os.path.join(tmp, f"音{f}.wav"); tone(F[f], f, 10 if f == 900 else 2)   # 900 は長い音（圧縮して保存される）
    async with async_playwright() as p:
        b = await p.chromium.launch(executable_path="/usr/bin/google-chrome", args=["--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream"])
        errs = []
        async def ctx(): c = await b.new_context(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True, permissions=["camera", "microphone"]); await c.add_init_script(HOOK); return c
        async def page(c, who): q = await c.new_page(); q.on("pageerror", lambda e: errs.append(f"{who}: {e}")); q.on("dialog", lambda d: asyncio.ensure_future(d.accept())); return q
        async def start(h):
            if not await h.evaluate("document.body.classList.contains('edit')"): await h.evaluate("document.getElementById('gear').click()")
            await h.click("#liveBtn"); await h.fill("#inLivePass", PASS); await h.click("#liveStart"); await wait_for(h, "document.getElementById('liveStatus').textContent === '配信中'", 40000); return await h.input_value("#liveUrl")
        async def host(name):
            h = await page(await ctx(), name); await h.goto(URL); await h.wait_for_timeout(1500)
            if not await h.evaluate("document.body.classList.contains('edit')"): await h.evaluate("document.getElementById('gear').click()")
            await h.click("#liveBtn"); await h.uncheck("#chkMic"); await h.fill("#inHostName", name); return h, await start(h)
        ON = "!document.getElementById('chatBar').classList.contains('hidden')"
        async def viewer(link, h, name):
            v = await page(await ctx(), name); await v.goto(link); await v.wait_for_timeout(400); await v.evaluate("n => localStorage.setItem('hct-chatname-v1', n)", name); await v.reload(); await v.wait_for_timeout(400)
            await v.fill("#watchPass", PASS); await v.tap("#camStartBtn"); await wait_for(v, ON)
            vid = await v.evaluate("localStorage.getItem('hct-vid-v1')"); await h.evaluate("v => { const m = JSON.parse(localStorage.getItem('hct-coins-v1') || '{}'); m[v] = {n: 90000, name: 'x'}; localStorage.setItem('hct-coins-v1', JSON.stringify(m)); }", vid)
            await v.reload(); await wait_for(v, ON); await wait_for(v, "document.getElementById('coinN').textContent !== ''"); await v.wait_for_timeout(700); return v
        async def give(v, h, g):                       # 贈って、視聴者と配信者で鳴った音を返す（両方同じはず）
            for q in (v, h): await q.evaluate("__play.length = 0")
            await v.tap("#giftOpen"); await v.tap(f"#giftGrid [data-g={g}]"); await v.wait_for_timeout(900)
            if await v.is_visible("#giftClose"): await v.tap("#giftClose")
            x, y = await v.evaluate(SND), await h.evaluate(SND); return x if x == y else {"viewer": x, "host": y}

        adm = await page(await b.new_context(viewport={"width": 820, "height": 1180}), "admin"); await adm.add_init_script(HOOK); await adm.goto(ADMIN)
        await wait_for(adm, "!document.getElementById('loginBtn').disabled"); await adm.evaluate("__calTestLogin('u-op', 'op@example.com', 'Op')")
        await wait_for(adm, "!document.getElementById('vDenied').classList.contains('hidden')", 10000)
        uid = await adm.text_content("#deniedUid"); tok = await adm.evaluate("firebase.auth().currentUser.getIdToken()")
        doc = lambda n=100, **k: {"fields": {"name": {"stringValue": "x"}, "ver": {"stringValue": "1"}, "wav": {"bytesValue": base64.b64encode(b"a" * n).decode()}, **k}}
        check("rules: only the admin can write", fs_call("PATCH", "giftsounds/rose", None, doc()) == 403 and fs_call("PATCH", "giftsounds/rose", tok, doc()) == 403 and fs_call("DELETE", "giftsounds/rose", tok) == 403)
        fs_call("PATCH", f"admins/{uid}", body={"fields": {"on": {"booleanValue": True}}})
        check("rules: too large / extra fields refused even for the admin", fs_call("PATCH", "giftsounds/rose", tok, doc(200001)) == 403 and fs_call("PATCH", "giftsounds/rose", tok, doc(x={"stringValue": "1"})) == 403)
        await adm.reload(); await wait_for(adm, "!document.getElementById('vMain').classList.contains('hidden')", 15000)

        A, la = await host("Aさん"); B, lb = await host("Bさん"); va = await viewer(la, A, "たろう"); vb = await viewer(lb, B, "はなこ")
        await wait_for(adm, "document.querySelectorAll('#lives .live.on').length === 2", 30000)
        gifts = await adm.evaluate("[...document.querySelectorAll('#lives .live')][0].querySelectorAll('.gc label span').length && [...[...document.querySelectorAll('#lives .live')][0].querySelectorAll('.gc label span')].map(x => x.textContent)")
        std = await adm.evaluate("[...document.querySelectorAll('#gsStd .g')].map(x => x.textContent)")
        check("admin's standard list has every gift, plus the rest", std == gifts + ["ほかのギフト全部"], std)
        check("nothing set: built-in sound", await give(va, A, "rose") == BUILTIN)

        await adm.click("#gsBox summary")
        S = lambda t: f'#gsStd .gs:has(.g:text-is("{t}"))'
        async def pick(row, f):
            async with adm.expect_file_chooser() as fc: await adm.click(row + " .pk")
            await (await fc.value).set_files(F[f])
        async def pickstd(t, f): await pick(S(t), f); await adm.locator(S(t) + ".set", has_text=f"音{f}.wav").wait_for(timeout=8000); await A.wait_for_timeout(1500)
        await pickstd("🌹 バラ", 300)
        check("standard for a gift: every live, at once, without reloading", await give(va, A, "rose") == [300] and await give(vb, B, "rose") == [300])
        check("other gifts keep the first sound", await give(va, A, "pencil") == BUILTIN)
        await adm.evaluate("__play.length = 0"); await adm.click(S("🌹 バラ") + " .pl"); await adm.wait_for_timeout(700)
        check("admin can listen to a standard sound", await adm.evaluate(SND) == [300])

        # 個別：Aさんだけ、バラを別の音に
        await adm.click(panel("Aさん") + " > summary")
        R = panel("Aさん") + ' .gsl .gs:has(.g:text-is("🌹 バラ"))'
        check("per-live list starts as the standard", await adm.text_content(R + " .n") == "標準と同じ")
        await pick(R, 500); await adm.locator(R + ".set", has_text="音500.wav").wait_for(timeout=8000); await A.wait_for_timeout(700)
        check("one streamer only: A changes, B keeps the standard", await give(va, A, "rose") == [500] and await give(vb, B, "rose") == [300])
        await adm.evaluate("__play.length = 0"); await adm.click(R + " .pl"); await adm.wait_for_timeout(1000)
        check("admin can listen to a streamer's sound", await adm.evaluate(SND) == [500])
        await pickstd("🌹 バラ", 700)
        check("changing the standard does not touch the individual one", await give(va, A, "rose") == [500] and await give(vb, B, "rose") == [700])
        await adm.screenshot(path="dev/tests/shots/gs-admin.png", full_page=True)
        await adm.set_viewport_size({"width": 390, "height": 844}); await adm.locator("#gsBox").screenshot(path="dev/tests/shots/gs-admin-phone.png")
        check("fits a phone", await adm.evaluate("document.documentElement.scrollWidth <= 390")); await adm.set_viewport_size({"width": 820, "height": 1180})

        # 決めていないギフト全部
        await pickstd("ほかのギフト全部", 900)
        check("'all the rest' applies only to gifts without their own", await give(va, A, "pencil") == [900] and await give(va, A, "rose") == [500] and await give(vb, B, "rose") == [700])
        check("host sees which gifts are special", "音900.wav" in await A.text_content("#gsndName") and "🌹" in await A.text_content("#gsndName"), await A.text_content("#gsndName"))

        # 名前を変える（音はそのまま）。標準と、この配信者だけの音の両方
        reqs0 = []; A.on("request", lambda q: reqs0.append(q.url) if "giftsounds/" in q.url else None)
        async def rename(row, x, key=None):
            await adm.click(row + " .nb"); await adm.fill(row + " .ed input", x)
            await (adm.press(row + " .ed input", "Enter") if key else adm.click(row + ' .ed button[type=submit]'))
        await rename(S("ほかのギフト全部"), "ピコーン"); await rename(R, "ねこの声", True)
        await adm.locator(S("ほかのギフト全部") + ' .n:text-is("ピコーン")').wait_for(timeout=8000); await adm.locator(R + ' .n:text-is("ねこの声")').wait_for(timeout=8000); await A.wait_for_timeout(1200)
        check("sounds can be renamed, streamer's screen follows, nothing is downloaded again", "ピコーン" in await A.text_content("#gsndName") and not reqs0, (await A.text_content("#gsndName"), reqs0))
        check("renaming leaves the sounds alone", await give(va, A, "pencil") == [900] and await give(va, A, "rose") == [500])
        await adm.click(R + " .nb"); await adm.fill(R + " .ed input", "やっぱりやめ"); await adm.wait_for_timeout(2500); editing = await adm.input_value(R + " .ed input")
        await adm.set_viewport_size({"width": 390, "height": 844}); fits = await adm.evaluate("document.documentElement.scrollWidth <= 390"); await adm.locator(R).screenshot(path="dev/tests/shots/gs-name.png"); await adm.locator("#gsBox").screenshot(path="dev/tests/shots/gs-admin-phone.png"); await adm.set_viewport_size({"width": 820, "height": 1180})
        await adm.click(R + " .cx")
        check("typing is not interrupted, cancel keeps the name, fits a phone", editing == "やっぱりやめ" and fits and await adm.text_content(R + " .n") == "ねこの声")

        # 残ること：管理サイトを閉じても、配信者が開き直しても、新しい視聴者・新しい配信者にも
        await adm.close()
        reqs = []; A.on("request", lambda q: reqs.append(q.url) if "giftsounds" in q.url else None)
        await A.reload(); await A.wait_for_timeout(1500); await start(A); await wait_for(va, ON, 40000); await va.wait_for_timeout(1500)
        check("kept after the streamer reloads, admin site closed", await give(va, A, "rose") == [500] and await give(va, A, "pencil") == [900])
        check("unchanged sounds are not downloaded again", reqs and all("mask" in u for u in reqs), reqs)
        C, lc = await host("Cさん"); vc = await viewer(lc, C, "じろう")
        check("a new streamer and a new viewer get the standard by themselves", await give(vc, C, "rose") == [700] and await give(vc, C, "pencil") == [900])
        await C.evaluate("document.getElementById('gsndBox').open = true"); await C.uncheck("#chkGsnd"); await C.wait_for_timeout(400)
        check("streamer can still switch all of it off", (await vc.evaluate("__play.length = 0"), await give(vc, C, "rose"))[1]["viewer"] == [])
        await C.check("#chkGsnd"); await C.wait_for_timeout(700)
        check("and on again", await give(vc, C, "rose") == [700])

        # 戻す
        adm = await page(adm.context, "admin"); await adm.goto(ADMIN); await wait_for(adm, "!document.getElementById('vMain').classList.contains('hidden')", 20000)
        await wait_for(adm, "document.querySelectorAll('#lives .live.on').length === 3", 30000); await adm.click("#gsBox summary")
        check("admin site shows the saved names again", "音700.wav" in await adm.text_content(S("🌹 バラ")) and "ピコーン" in await adm.text_content(S("ほかのギフト全部")))
        await adm.click(panel("Aさん") + " > summary"); check("the individual name survives the streamer's reload", await adm.text_content(R + " .n") == "ねこの声"); await adm.click(R + " .rs"); await A.wait_for_timeout(1200)
        check("individual back to the standard", await give(va, A, "rose") == [700] and await adm.text_content(R + " .n") == "標準と同じ")
        await adm.click(S("🌹 バラ") + " .rs"); await A.wait_for_timeout(1500)
        check("standard removed: falls to 'all the rest'", await give(va, A, "rose") == [900] and await give(vb, B, "rose") == [900])
        await adm.click(S("ほかのギフト全部") + " .rs"); await A.wait_for_timeout(1500)
        check("all removed: built-in sound", await give(va, A, "rose") == BUILTIN and fs_call("GET", "giftsounds", None) == {})
        await A.set_input_files("#gsndIn", F[300]); await A.wait_for_timeout(900); await pickstd("🌹 バラ", 700)
        check("streamer's own pick stays for gifts without a standard", await give(va, A, "pencil") == [300] and await give(va, A, "rose") == [700])
        check("no page errors", not errs, errs)
        await b.close()
    if proc: proc.terminate()
    if eproc: eproc.terminate()
    print(f"\n{sum(results)}/{len(results)} passed")
if __name__ == "__main__": asyncio.run(main())
