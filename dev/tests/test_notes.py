"""勉強の軌跡（ノートの写真）：配信者が投稿 → パスワードが合った視聴者だけが「勉強の軌跡W」で見られる"""
import asyncio, sys
from playwright.async_api import async_playwright
sys.path.insert(0, "dev/tests")
from test_live import ensure_signal_server, wait_for

URL = "http://localhost:8765/index.html?sig=127.0.0.1:9000"
SHOTS = "dev/tests/shots"
PASS = "革命の部屋"
IMG1, IMG2 = "icon-192.png", "icon-180.png"
results = []
def check(name, cond, extra=""):
    results.append(bool(cond))
    print(("PASS " if cond else "FAIL ") + name + (("  " + str(extra)) if extra else ""))

N = "NOTES.length"   # ページの中の変数は見えないので、画面の要素で数える
GRID = "document.querySelectorAll('#notesGrid button').length"

async def viewer(b, link, pw, errs, name):
    c = await b.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2, is_mobile=True, has_touch=True)
    v = await c.new_page(); v.on("pageerror", lambda e: errs.append(f"{name}: " + str(e)))
    await v.goto(link); await v.wait_for_timeout(500)
    await v.fill("#watchPass", pw); await v.click("#camStartBtn")
    return v

async def main():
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
        check("host: no notes yet", await host.text_content("#notesTotal") == "まだありません")
        check("host: ✍️ hidden before going live", not await host.is_visible("#noteBtn"))
        await host.fill("#inLivePass", PASS); await host.uncheck("#chkMic")
        await host.click("#liveStart")
        await wait_for(host, "document.getElementById('liveStatus').textContent === '配信中'")
        link = await host.input_value("#liveUrl")

        # 視聴者が入る前に1枚投稿（設定画面から）
        await host.set_input_files("#noteIn2", IMG1)
        check("host: 1 note in panel", await wait_for(host, "document.getElementById('notesTotal').textContent === '1枚'", 5000))
        check("host: thumbnail listed", await host.evaluate("document.querySelectorAll('#noteList .ni').length") == 1)
        await host.click("#doneBtn"); await host.wait_for_timeout(300)
        check("host: ✍️ shown on the live screen", await host.is_visible("#noteBtn"))

        a = await viewer(b, link, PASS, errs, "viewerA")
        await wait_for(a, "!document.getElementById('chatBar').classList.contains('hidden')", 15000)
        check("viewer: 勉強の軌跡W button appears", await wait_for(a, "!document.getElementById('notesOpen').classList.contains('hidden')", 8000))
        check("viewer: badge shows 1 new", await wait_for(a, "document.getElementById('notesNew').textContent === '1'", 3000))
        check("viewer: button label", "勉強の軌跡W" in await a.text_content("#notesOpen"))

        # 配信中に ✍️ から投稿 → 視聴者に届く
        await a.wait_for_timeout(4200)                     # 入った直後のまとめて届く分は知らせないため、少し待つ
        await host.set_input_files("#noteIn", [IMG2])
        check("viewer: new note toast", await wait_for(a, "document.getElementById('toast').textContent.includes('ノートが届きました')", 8000))
        check("viewer: badge shows 2", await wait_for(a, "document.getElementById('notesNew').textContent === '2'", 3000))
        await a.screenshot(path=f"{SHOTS}/n0-viewer-button.png")

        # 一覧を開く：ノートだけが全画面に出る
        await a.click("#notesOpen")
        check("viewer: notes view opens", await a.is_visible("#notesView"))
        check("viewer: 2 notes in grid", await a.evaluate(GRID) == 2)
        check("viewer: badge cleared", await a.text_content("#notesNew") == "")
        check("viewer: notes view covers the stream",
              await a.evaluate("document.getElementById('notesView').contains(document.elementFromPoint(195, 600))"))
        check("viewer: count label", await a.text_content("#notesCount") == "2枚")
        # 見たあとにページを読み込み直しても、見たノートは未読に戻らない（新しいものだけ未読になる）
        await a.click("#notesClose")
        await a.reload(); await a.wait_for_timeout(500)
        await wait_for(a, "!document.getElementById('chatBar').classList.contains('hidden')", 15000)
        check("viewer: seen notes stay read after reload", await wait_for(a, "document.getElementById('notesOpen').classList.contains('hidden') === false && document.querySelector('#notesNew').textContent === ''", 10000) and await a.text_content("#notesNew") == "", await a.text_content("#notesNew"))
        await a.click("#notesOpen")
        await a.wait_for_timeout(300)
        await a.screenshot(path=f"{SHOTS}/n1-viewer-grid.png")
        await a.click("#notesGrid button >> nth=0")       # 新しいものが上
        check("viewer: single view opens", await a.is_visible("#noteOne"))
        check("viewer: newest is 2 / 2", await a.text_content("#noteIdx") == "2 / 2")
        check("viewer: next disabled at the end", await a.is_disabled("#noteNext"))
        await a.click("#notePrev")
        check("viewer: prev goes to 1 / 2", await a.text_content("#noteIdx") == "1 / 2")
        await a.click("#noteZoom")
        check("viewer: zoom x2", await a.evaluate("document.getElementById('noteScroll').className") == "z2")
        w = await a.evaluate("document.getElementById('noteImg').getBoundingClientRect().width")
        check("viewer: zoomed image is wider than the screen", w > 700, w)
        await a.screenshot(path=f"{SHOTS}/n2-viewer-one.png")
        await a.click("#noteZoom"); await a.click("#noteZoom")
        check("viewer: zoom cycles back", await a.evaluate("document.getElementById('noteScroll').className") == "")
        await a.click("#noteBack")
        check("viewer: back to grid", await a.is_visible("#notesView") and not await a.is_visible("#noteOne"))
        await a.click("#notesClose")
        check("viewer: back to the stream", not await a.is_visible("#notesView"))

        # 配信者が1枚消す → 視聴者からも消える
        await host.evaluate("document.getElementById('gear').click()"); await host.click("#liveBtn")
        await host.click("#noteList .ni >> nth=0 >> button")
        check("host: 1 note left", await wait_for(host, "document.getElementById('notesTotal').textContent === '1枚'", 3000))
        await a.click("#notesOpen")
        check("viewer: deleted note removed", await wait_for(a, GRID + " === 1", 5000))
        await a.click("#notesClose")

        # あとから入った視聴者にも届く
        bb = await viewer(b, link, PASS, errs, "viewerB")
        check("late viewer gets the note", await wait_for(bb, "!document.getElementById('notesOpen').classList.contains('hidden') && document.getElementById('notesNew').textContent === '1'", 15000))

        # パスワードが違う人には届かない
        cc = await viewer(b, link, "ちがう", errs, "viewerC")
        await wait_for(cc, "document.getElementById('camMsgText').textContent.includes('パスワードが違います')", 10000)
        await cc.wait_for_timeout(1000)
        check("wrong password: no notes", not await cc.is_visible("#notesOpen"))

        # 配信者のページを読み込み直してもノートは残る
        await host.reload(); await host.wait_for_timeout(1500)
        await host.evaluate("document.body.classList.contains('edit') || document.getElementById('gear').click()")
        await host.click("#liveBtn")
        check("host: note kept after reload", await wait_for(host, "document.getElementById('notesTotal').textContent === '1枚'", 5000))
        await host.click("#notesClear")
        check("host: cleared", await host.text_content("#notesTotal") == "まだありません")

        check("no page errors", not errs, errs)
        await b.close()
    if proc: proc.terminate()
    print(f"{sum(results)}/{len(results)} passed")
    sys.exit(0 if all(results) else 1)

asyncio.run(main())
