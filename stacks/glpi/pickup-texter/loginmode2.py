import asyncio, sys, os
sys.path.insert(0, "/app")
import nodriver as uc

async def main():
    b = await uc.start(
        headless=False,
        browser_args=["--no-sandbox", "--no-first-run", "--no-default-browser-check",
                      "--user-data-dir=/data/gvprofile", "--window-size=1200,850"],
    )
    tab = await b.get("https://voice.google.com")
    print("LOGIN-BROWSER-OPEN", flush=True)
    # wait for trigger file, then close GRACEFULLY so cookies flush to profile
    while not os.path.exists("/tmp/closelogin"):
        await asyncio.sleep(3)
    try:
        b.stop()
    except Exception:
        pass
    print("CLOSED-CLEAN", flush=True)

asyncio.run(main())
