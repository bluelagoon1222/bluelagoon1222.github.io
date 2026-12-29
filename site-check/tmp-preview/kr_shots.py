import asyncio, json, sys
from playwright.async_api import async_playwright
BASE = sys.argv[1]; OUT = sys.argv[2]
async def main():
    res = {}
    async with async_playwright() as p:
        try: b = await p.chromium.launch(channel="chrome")
        except Exception: b = await p.chromium.launch()
        for name, vp, mob in (("pc", {"width": 1280, "height": 900}, False), ("m360", {"width": 360, "height": 780}, True)):
            for c in ("kr", "us"):
                ctx = await b.new_context(viewport=vp, is_mobile=mob, device_scale_factor=1)
                pg = await ctx.new_page(); errs = []
                pg.on("pageerror", lambda e: errs.append(str(e)))
                await pg.goto(f"{BASE}/leaders-us/" + ("?c=kr" if c == "kr" else ""), wait_until="networkidle")
                await pg.wait_for_timeout(2500)
                info0 = await pg.evaluate("() => !!document.querySelector('#sjt .sjt-blk')")
                await pg.keyboard.press("Escape"); await pg.wait_for_timeout(400)
                await pg.evaluate("() => { const t=document.querySelector('#sjt'); if (t && t.querySelector('.sjt-blk')) t.style.display='none'; }")
                info = await pg.evaluate("""() => ({sw: document.documentElement.scrollWidth, cw: document.documentElement.clientWidth,
                  title: document.title, meta: document.querySelector('#meta').innerText, lead: (document.querySelector('#app > .lead')||{}).innerText,
                  rows: document.querySelectorAll('#secT tbody tr').length, leaders: document.querySelectorAll('#detail tbody tr').length,
                  sel: [...document.querySelectorAll('#ctry button')].map(b=>b.getAttribute('aria-pressed')), font: getComputedStyle(document.querySelector('.sym')||document.body).fontFamily, fontOk: [...document.fonts].filter(f=>/Noto/.test(f.family)&&f.status==='loaded').length, fontAll: [...document.fonts].filter(f=>/Noto/.test(f.family)).length, body: document.body.dataset.c,
                  tourBtn: !!document.querySelector('#sjt-btn'), wide: [...document.querySelectorAll('body *')].filter(e=>{const r=e.getBoundingClientRect(); return r.right>document.documentElement.clientWidth+1 && !e.closest('.scroll')}).slice(0,8).map(e=>e.tagName+'.'+e.className+' '+(e.textContent||'').slice(0,40)+' R'+Math.round(e.getBoundingClientRect().right)), today: (document.querySelector('#sjv')||{}).innerText||''})""")
                info["errors"] = errs; info["tour_auto"] = info0
                info["cssStatus"] = await pg.evaluate("() => fetch('/fonts/noto-sans-kr.css').then(r=>r.status).catch(e=>String(e))")
                await pg.evaluate("() => window.scrollTo(0,0)"); await pg.wait_for_timeout(300)
                await pg.screenshot(path=f"{OUT}/{name}-{c}-view.png")
                await pg.screenshot(path=f"{OUT}/{name}-{c}.png", full_page=True)
                if c == "us":   # toggle to kr by click
                    await pg.click("#ctry button[data-c=kr]"); await pg.wait_for_timeout(2500)
                    info["after_click"] = await pg.evaluate("() => ({url: location.search, body: document.body.dataset.c, lead: (document.querySelector('#app > .lead')||{}).innerText, title: document.title})")
                # tour
                try:
                    await pg.evaluate("() => { const t=document.querySelector('#sjt'); if (t) t.style.display=''; }")
                    await pg.click("#sjt-btn", timeout=3000); await pg.wait_for_timeout(800)
                    await pg.screenshot(path=f"{OUT}/{name}-{c}-tour.png")
                    info["tour_text"] = await pg.evaluate("() => (document.querySelector('.sjt-pop, [class*=sjt]')||{}).innerText || ''")
                except Exception as e:
                    info["tour_err"] = repr(e)[:200]
                res[f"{name}-{c}"] = info
                await ctx.close()
        await b.close()
    json.dump(res, open(f"{OUT}/kr_shots.json", "w"), ensure_ascii=False, indent=1)
asyncio.run(main())
