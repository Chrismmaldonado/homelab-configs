"""One-shot interactive login: opens nodriver chrome at voice.google.com on DISPLAY :99
(visible via noVNC). Human signs in; profile persists in /data/gvprofile."""
import asyncio, sys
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
    while True:
        await asyncio.sleep(3600)

asyncio.run(main())
