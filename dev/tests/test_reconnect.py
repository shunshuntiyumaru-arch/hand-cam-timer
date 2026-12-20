"""待ち合わせサーバーとの接続が切れたとき（スマホがほかのアプリに切り替わった・回線が一瞬切れたなど）。
サーバーを止めて、しばらくして動かし直し、配信する側が自動で名前を載せ直して、視聴者がつながることを確かめる。
止めたサーバーは、つながっていた接続を切らずに残す（スマホが裏に回ったあとと同じく、配信する側は切れたことに気づけない）。
直す前は、配信する側は「配信中」のままで、視聴者には「配信を待っています」と出続けていた。
視聴者の待ち画面の「パスワードを入れ直す」も確かめる。
このテストは自分専用の待ち合わせサーバーを 127.0.0.1:9001 で動かす（test_live.py の 9000 とは別）。"""
import asyncio, subprocess, time, urllib.request
from playwright.async_api import async_playwright

PORT = 9001
URL = f"http://localhost:8765/index.html?sig=127.0.0.1:{PORT}"
PASS = "革命の部屋"
results = []
def check(name, cond, extra=""):
    results.append(bool(cond))
    print(("PASS " if cond else "FAIL ") + name + (("  " + str(extra)) if extra else ""))

def up():
    try: urllib.request.urlopen(f"http://127.0.0.1:{PORT}/peerjs/id", timeout=2); return True
    except Exception: return False
def start_server():
    proc = subprocess.Popen(["npx", "--yes", "peer@1.0.2", "--port", str(PORT), "--host", "127.0.0.1"],
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for _ in range(120):
        if up(): return proc
        time.sleep(0.5)
    raise SystemExit("待ち合わせサーバーを起動できませんでした")
def stop_server(proc):
    proc.terminate()
    try: proc.wait(10)
    except Exception: proc.kill()
    subprocess.run(["pkill", "-f", "--", f"--port {PORT} --host"], check=False)   # npx の下で動いている node も止める
    for _ in range(20):
        if not up(): return
        time.sleep(0.5)
    raise SystemExit("待ち合わせサーバーを止められませんでした")

async def wait_for(pg, expr, timeout=15000):
    try: await pg.wait_for_function(expr, timeout=timeout); return True
    except Exception: return False

ON = "document.getElementById('liveStatus').textContent === '配信中'"
MSG = "document.getElementById('camMsgText').textContent"

async def main():
    proc = start_server()
    async with async_playwright() as p:
        b = await p.chromium.launch(executable_path="/usr/bin/google-chrome", args=[
            "--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream", "--autoplay-policy=no-user-gesture-required"])
        errs = []
        mk = lambda **k: b.new_context(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True, **k)
        hctx = await mk(permissions=["camera", "microphone"])
        host = await hctx.new_page(); host.on("pageerror", lambda e: errs.append("host: " + str(e)))
        await host.goto(URL); await host.wait_for_timeout(1500)
        if not await host.evaluate("document.body.classList.contains('edit')"):
            await host.evaluate("document.getElementById('gear').click()")
        await host.click("#liveBtn")
        await host.fill("#inLivePass", PASS)
        await host.click("#liveStart")
        check("host on air", await wait_for(host, ON))
        link = await host.input_value("#liveUrl")
        octx = await mk(); o = await octx.new_page(); o.on("pageerror", lambda e: errs.append("old viewer: " + str(e)))
        await o.goto(link); await o.wait_for_timeout(500)
        await o.fill("#watchPass", PASS); await o.click("#camStartBtn")
        check("viewer watching before", await wait_for(o, "document.getElementById('video').videoWidth > 0"))

        # 待ち合わせサーバーが止まる
        stop_server(proc)
        ok = await wait_for(host, "document.getElementById('liveStatus').textContent.includes('待ち合わせサーバー')", 35000)
        check("host shows it lost the server", ok, await host.text_content("#liveStatus"))
        proc = start_server()

        ok = await wait_for(host, ON, 40000)
        check("host back on air by itself after server returns", ok, await host.text_content("#liveStatus"))
        await host.wait_for_timeout(2000)
        t0 = await o.evaluate("document.getElementById('video').currentTime")
        await o.wait_for_timeout(1500)
        check("viewer from before is still watching (not dropped)", await o.evaluate("document.getElementById('video').currentTime") > t0
              and await o.evaluate("document.getElementById('camMsg').classList.contains('hidden')"))
        check("count still 1 + viewer", await host.text_content("#liveCount") == "1", await host.text_content("#liveCount"))
        await octx.close()

        vctx = await mk(); v = await vctx.new_page(); v.on("pageerror", lambda e: errs.append("viewer: " + str(e)))
        await v.goto(link); await v.wait_for_timeout(500)
        await v.fill("#watchPass", PASS); await v.click("#camStartBtn")
        check("new viewer can watch", await wait_for(v, "document.getElementById('video').videoWidth > 0", 20000))
        await vctx.close()

        # 視聴者の待ち画面：パスワードを入れ直せる
        host.on("dialog", lambda d: asyncio.ensure_future(d.accept()))
        await host.click("#liveStop")
        wctx = await mk(); w = await wctx.new_page(); w.on("pageerror", lambda e: errs.append("waiter: " + str(e)))
        await w.goto(link); await w.wait_for_timeout(500)
        await w.fill("#watchPass", "まちがい"); await w.click("#camStartBtn")
        ok = await wait_for(w, MSG + ".includes('配信を待っています')", 10000)
        check("waiting screen", ok, await w.text_content("#camMsgText"))
        check("waiting: link hint and re-enter button", await w.is_visible("#watchHelp") and await w.is_visible("#watchRepass"))
        await w.click("#watchRepass")
        check("re-enter: password box back", await w.is_visible("#watchPass") and await w.is_visible("#camStartBtn"))
        await w.fill("#watchPass", PASS); await w.click("#camStartBtn")
        await host.click("#liveStart")
        check("host on air again", await wait_for(host, ON, 40000))
        check("viewer joins with new password", await wait_for(w, "document.getElementById('video').videoWidth > 0", 20000),
              await w.text_content("#camMsgText"))
        check("help hidden while watching", not await w.is_visible("#watchHelp"))

        check("no page errors", not errs, errs)
        await b.close()
    stop_server(proc)
    print(f"{sum(results)}/{len(results)} passed")

if __name__ == "__main__":
    asyncio.run(main())
