#!/usr/bin/env python3
"""SJ Market Desk 점검 도구. 매일 자동 점검과 새 페이지를 올리기 전 점검에 같은 파일을 쓴다.

  python site-check/check_sites.py                          모든 페이지(실제 사이트)와 자동 갱신 작업
  python site-check/check_sites.py --only leaders-us        한 페이지만
  python site-check/check_sites.py --local . --only 새폴더   올리기 전: 이 폴더의 작업본으로 점검
  python site-check/check_sites.py --local . --only 새폴더 --strict   새 페이지 기준(주의도 모두 문제로 본다)
    --data out     자료 브랜치(<이름>-data)를 아직 안 올렸을 때, 이 폴더의 파일을 대신 보여 준다
    --shots 폴더   화면 사진을 남긴다. 점검을 통과해도 사진은 직접 본다

무엇을 보나
  화면   PC(1280)·휴대폰(360, 갤럭시 기본형) 너비로 실제로 열어 오류, 멈춘 화면, 가로 넘침, '오늘 N명', '? 사용법',
         허브로 가는 단추, 스크롤할 때 위에 붙는 막대가 화면을 너무 가리는지를 본다
  이동   허브 목록에서 열리는지, 허브의 '? 사용법'이 그 페이지 안내를 여는지, 허브 목록과 SITES.md가 같은지
  갱신   예약된 자동 갱신이 실패했거나 멈췄는지(GitHub Actions)
방문자 집계 주소는 가짜 값으로 막으므로 점검해도 방문자 수가 늘지 않는다.
문제가 하나라도 있으면 종료 코드 1(예약 실행에서는 GitHub가 저장소 주인에게 메일을 보낸다).
필요: pip install playwright (브라우저는 설치된 Chrome을 쓰고, 없으면 playwright의 chromium)
"""
import argparse, asyncio, datetime as dt, json, mimetypes, os, re, sys, threading, time, urllib.error, urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

LIVE = "https://bluelagoon1222.github.io"
OWNER = "bluelagoon1222"
HUB_REPO = "bluelagoon1222.github.io"
ROOT = Path(__file__).resolve().parent.parent
KST = dt.timezone(dt.timedelta(hours=9))
UA = {"User-Agent": "sj-market-desk-check"}
# 기준을 만들기 전부터 있던 페이지의 예외. 고치면 여기서 뺀다. 새 페이지는 여기에 넣지 않는다
KNOWN = {
    "etf-proposal": {"notice"}, "stock-proposal": {"notice"}, "proposal-maker": {"notice"},   # 안내 문구가 첫 화면이 아니라 완성된 제안서 안에 있다
    "AI-Model-Map": {"notice"}, "seminar-desk": {"notice"},                                   # 투자 정보가 아닌 페이지
}
STICKY = 0.35   # 휴대폰에서 스크롤할 때 위에 붙는 막대가 화면 높이의 이만큼을 넘으면 글을 읽기 어렵다(2026-12-29 BIG VOICES가 50%였다)


# ---------------------------------------------------------------- 점검할 페이지: SITES.md가 기준
def load_pages(root):
    md = (Path(root) / "SITES.md").read_text(encoding="utf-8")
    out = [dict(id="hub", name="SJ Market Desk 허브", path="/", level="home", when="", repo=HUB_REPO)]
    for m in re.finditer(r"^\| *(.+?) *\| *(별도 저장소|허브 폴더) `([^`]+?)/?` *\| *(.+?) *\| *(https://\S+?) *\|", md, re.M):
        name = re.sub(r"^\W+\s*", "", m[1])
        folder = m[2] == "허브 폴더"
        out.append(dict(id=m[3], name=name, path=f"/{m[3]}/", level="hub", when=m[4], repo=HUB_REPO if folder else m[3]))
    sec2 = md.split("## 2.", 1)[-1].split("## 3.", 1)[0]
    for m in re.finditer(r"^\| `([a-z0-9-]+)/` \| *(.+?) *\|", sec2, re.M):
        if m[1] != "site-check" and (Path(root) / m[1] / "index.html").exists():
            out.append(dict(id=m[1], name=re.sub(r"\s*\(.*", "", m[2]), path=f"/{m[1]}/", level="hidden", when="", repo=HUB_REPO))
    for m in re.finditer(r"^\| `([A-Za-z0-9-]+)` \| *(.+?) *\|", md.split("## 3.", 1)[-1].split("## 4.", 1)[0], re.M):
        if "Pages 운영 중" in m[2]:
            out.append(dict(id=m[1], name=m[2].split(".")[0], path=f"/{m[1]}/", level="hidden", when="", repo=m[1]))
    return out


# ---------------------------------------------------------------- 올리기 전 점검용 서버: 작업본 우선, 없으면 실제 사이트에서 받아 온다
def serve(root):
    root, cache = Path(root).resolve(), {}

    class H(BaseHTTPRequestHandler):
        def log_message(self, *a): pass

        def do_GET(self):
            p = urllib.request.unquote(self.path.split("?")[0].split("#")[0])
            p += "index.html" if p.endswith("/") else ""
            f, code, body = (root / p.lstrip("/")).resolve(), 200, b""
            if root in f.parents and f.is_file():
                body = f.read_bytes()
            else:
                if p not in cache:
                    try:
                        with urllib.request.urlopen(urllib.request.Request(LIVE + urllib.request.quote(p), headers=UA), timeout=20) as r:
                            cache[p] = (200, r.read())
                    except urllib.error.HTTPError as e: cache[p] = (e.code, b"")
                    except Exception: cache[p] = (502, b"")
                code, body = cache[p]
            ext = Path(p).suffix.lower()
            if ext in (".html", ".js"): body = body.replace(LIVE.encode(), self.server.base.encode())
            typ = {".js": "text/javascript", ".html": "text/html", ".json": "application/json", ".css": "text/css"}.get(ext) or mimetypes.guess_type(p)[0] or "application/octet-stream"
            try:
                self.send_response(code)
                self.send_header("Content-Type", typ + ("; charset=utf-8" if ext in (".html", ".js", ".json", ".css", ".md", ".txt") else ""))
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            except (ConnectionError, OSError): pass

    class S(ThreadingHTTPServer): request_queue_size = 128    # 기본값 5로는 파일을 한꺼번에 받을 때 연결이 거절돼 헛경보가 난다
    s = S(("127.0.0.1", 0), H)
    s.base = f"http://127.0.0.1:{s.server_port}"
    threading.Thread(target=s.serve_forever, daemon=True).start()
    return s.base


# ---------------------------------------------------------------- 화면에서 재는 것
LOOK = r"""() => {
  const vis = e => { if (!e || !e.getClientRects().length) return false; const c = getComputedStyle(e); return c.visibility !== 'hidden' && c.display !== 'none' && c.opacity !== '0' };
  const W = document.documentElement.clientWidth, SW = document.documentElement.scrollWidth;
  const out = { w: W, over: SW - W, wide: [], load: '', fail: '', text: (document.body.innerText || '').replace(/\s+/g, '').length };
  const tw = document.createTreeWalker(document.body, 4); let n;
  while (n = tw.nextNode()) {
    const s = n.textContent.trim(); if (!s || s.length > 90) continue; const p = n.parentElement;
    if (!p || p.closest('script,style,option,#sjt,#tour,#sjfb') || !vis(p)) continue;
    if (!out.load && /불러오는 중|로딩 중|^loading/i.test(s)) out.load = s;
    if (!out.fail && /(불러오지|가져오지|읽지) 못했|연결 대기 중/.test(s)) out.fail = s;
  }
  if (out.over > 1) {
    for (const e of document.querySelectorAll('body *')) {
      const r = e.getBoundingClientRect(); if (r.right <= W + 1 || r.width < 2 || !vis(e)) continue;
      let q = e.parentElement, box = false; while (q && q !== document.body) { if (getComputedStyle(q).overflowX !== 'visible') { box = true; break } q = q.parentElement }
      if (!box && getComputedStyle(e).position !== 'fixed') { out.wide.push(e.tagName.toLowerCase() + (e.id ? '#' + e.id : '') + (typeof e.className === 'string' && e.className ? '.' + e.className.trim().split(/\s+/)[0] : '') + ' ' + Math.round(r.right) + 'px'); if (out.wide.length > 2) break }
    }
    if (!out.wide.length) {                         // 칸은 제자리인데 긴 주소·영문이 삐져나온 경우
      const tx = document.createTreeWalker(document.body, 4);
      while (n = tx.nextNode()) {
        if (!n.textContent.trim() || !vis(n.parentElement)) continue; const g = document.createRange(); g.selectNodeContents(n);
        if ([...g.getClientRects()].some(r => r.right > W + 1)) { out.wide.push('글자 "' + n.textContent.trim().slice(0, 30) + '"'); break }
      }
    }
  }
  const v = document.querySelector('.today-visits'); out.today = !!(v && !v.hidden && vis(v) && /오늘/.test(v.textContent));
  out.guide = [...document.querySelectorAll('#sjt-btn,#bTour')].some(vis);
  out.home = [...document.querySelectorAll('a[href]')].some(a => vis(a) && new URL(a.href, location.href).origin === location.origin && /^\/(index\.html)?$/.test(new URL(a.href).pathname));
  out.pair = [...document.querySelectorAll('a[href*="#/"]')].filter(a => vis(a) && /^#\/[\w-]/.test(new URL(a.href).hash)).length;
  const ta = document.createTreeWalker(document.body, 4); let all = '';      // 접힌 칸·다른 탭에 있는 문구도 센다
  while (n = ta.nextNode()) if (!n.parentElement.closest('script,style,#sjt,#tour')) all += n.textContent;
  out.notice = /권유|투자\s*자문이\s*아니|보장하지\s*않|투자\s*(판단의?|책임)[^.]{0,20}참고|임직원\s*참고용/.test(all);
  out.view = !!document.querySelector('meta[name=viewport][content*="width=device-width"]');
  return out }"""
# 스크롤한 뒤 위에 붙어 있는 막대의 아래끝(px). 작은 단추 묶음은 세지 않는다
BAR = r"""() => { let h = 0; for (const x of [innerWidth * .2, innerWidth / 2]) for (const e of document.elementsFromPoint(x, 2)) for (let p = e; p && p !== document.body && p !== document.documentElement; p = p.parentElement) {
  if (!/fixed|sticky/.test(getComputedStyle(p).position)) continue; const r = p.getBoundingClientRect(); if (r.top <= 4 && r.width > innerWidth * .5) h = Math.max(h, r.bottom); break }
  return scrollY > 40 ? h / innerHeight : 0 }"""


async def look(ctx, base, pg, mobile, shots, strict=False):
    """한 너비로 열어 보고 (문제, 주의)를 돌려준다"""
    bad, note, errs, dead = [], [], [], []
    page = await ctx.new_page()
    page.on("pageerror", lambda e: errs.append(str(e).split("\n")[0][:140]))
    page.on("response", lambda r: dead.append(f"{r.status} {r.url.split('?')[0][-70:]}") if r.status >= 400 and (r.url.startswith(base) or "raw.githubusercontent.com" in r.url) else None)
    m = {}
    try:
        r = await page.goto(base + pg["path"] + "?notour", wait_until="domcontentloaded", timeout=30000)
        if not r or r.status >= 400: return [("open", f"페이지가 열리지 않습니다({r.status if r else '응답 없음'})")], []
        t0 = time.time()
        while time.time() - t0 < 20:                 # 자료가 그려지고 '오늘 N명'과 허브 단추가 뜰 때까지 최대 20초
            await page.wait_for_timeout(500)
            try: m = await page.evaluate(LOOK)
            except Exception: continue               # 화면이 다시 열리는 중
            ready = m["today"] and (m["home"] or pg["level"] == "home")   # 둘 다 공용 스크립트가 늦게 그린다. 느린 날 헛경보를 내지 않게 기다린다
            if not m["load"] and (ready or time.time() - t0 > 12) and time.time() - t0 > 2.5: break
    except Exception as e:
        return [("open", "페이지를 여는 중 멈췄습니다: " + str(e).split("\n")[0][:90])], []
    finally:
        if shots and m:
            try: await page.screenshot(path=str(Path(shots) / f"{pg['id']}-{'mobile' if mobile else 'pc'}.png"))
            except Exception: pass
        if not m: await page.close()
    if mobile:
        try:
            await page.evaluate("scrollTo(0, 1200)"); await page.wait_for_timeout(400)
            b = await page.evaluate(BAR)
            if b > STICKY: bad.append(("sticky", f"스크롤하면 위에 붙는 막대가 화면의 {b * 100:.0f}%를 가립니다"))
        except Exception: pass
    if errs: bad.append(("js", "화면 오류: " + errs[0] + (f" 외 {len(errs) - 1}건" if len(errs) > 1 else "")))
    if m.get("text", 0) < 60: bad.append(("blank", "빈 화면입니다"))
    if m.get("load"): bad.append(("load", f"20초가 지나도 '{m['load'][:30]}'에 멈춰 있습니다"))
    if m.get("fail"): bad.append(("data", "자료를 불러오지 못했습니다: " + m["fail"][:50]))
    if m.get("over", 0) > 1: (bad if mobile else note).append(("wide", f"가로로 {m['over']}px 넘칩니다" + (": " + ", ".join(m["wide"]) if m["wide"] else "")))
    if not m.get("view"): bad.append(("viewport", "휴대폰 화면 설정(viewport)이 없습니다"))
    if not m.get("today"): bad.append(("today", "'오늘 N명'이 보이지 않습니다"))
    if pg["level"] != "hidden" and not m.get("guide"): bad.append(("guide", "'? 사용법' 버튼이 없습니다"))
    if pg["level"] != "home":
        if not m.get("home"): bad.append(("home", "단독으로 열면 허브로 가는 단추가 없습니다"))
        if strict and not m.get("pair"): note.append(("pair", "'같이 볼 페이지' 링크가 없습니다"))
        if not m.get("notice"): note.append(("notice", "투자 권유가 아니라는 안내가 보이지 않습니다"))
    if dead: note.append(("dead", "받지 못한 파일: " + dead[0] + (f" 외 {len(dead) - 1}개" if len(dead) > 1 else "")))
    await page.close()
    return bad, note


async def in_hub(ctx, base, pg):
    """허브 목록에서 열고, 허브의 '? 사용법'으로 그 페이지의 안내가 열리는지"""
    page = await ctx.new_page()
    try:
        await page.goto(base + "/?notour#/" + pg["id"], wait_until="domcontentloaded", timeout=30000)
        st = {}
        for _ in range(34):
            await page.wait_for_timeout(500)
            st = await page.evaluate("""() => { const f = document.getElementById('fr'), a = document.getElementById('app'); let d = null; try { d = f.contentDocument } catch (e) {}
              const v = d && d.querySelector('.today-visits'), g = d && (d.getElementById('sjt-btn') || d.getElementById('bTour'));
              return { open: !!(a && !a.hidden), path: (() => { try { return f.contentWindow.location.pathname } catch (e) { return '' } })(), today: !!(v && !v.hidden && /오늘/.test(v.textContent)), guide: !!g, text: d && d.body ? d.body.innerText.length : 0 } }""")
            if st["open"] and st["today"] and st["guide"] and st["text"] > 60: break
        if not st.get("open") or st.get("path", "").lower() != pg["path"].lower(): return [("hub", "허브 목록에서 열리지 않습니다")]
        bad = []
        if not st["today"]: bad.append(("today", "허브 안에서 '오늘 N명'이 보이지 않습니다"))
        if not st["guide"]: return bad + [("guide", "허브의 '? 사용법'이 이 페이지 안내를 열지 못합니다")]
        opened = """() => { const d = document.getElementById('fr').contentDocument; return ['sjt', 'tour'].some(i => { const t = d.getElementById(i); return t && !t.hidden && t.getClientRects().length }) }"""
        for _ in range(3):
            if await page.evaluate(opened): return bad
            await page.evaluate("() => { const b = document.getElementById('sjt-btn'); if (b) b.click() }")
            await page.wait_for_timeout(1500)
        return bad if await page.evaluate(opened) else bad + [("guide", "허브의 '? 사용법'을 눌러도 안내가 열리지 않습니다")]
    except Exception as e:
        return [("hub", "허브에서 여는 중 멈췄습니다: " + str(e).split("\n")[0][:80])]
    finally:
        await page.close()


async def screens(pages, base, shots, workers, data=None, strict=False):
    from playwright.async_api import async_playwright
    res = {p["id"]: dict(id=p["id"], name=p["name"], url=LIVE + (("/#/" + p["id"]) if p["level"] == "hub" else p["path"]), level=p["level"], when=p["when"], pc=[], mobile=[], hub=[], notes=[]) for p in pages}
    listed = []
    async with async_playwright() as pw:
        try: br = await pw.chromium.launch(channel="chrome")
        except Exception: br = await pw.chromium.launch()

        async def ctx_of(mobile):
            c = await br.new_context(locale="ko-KR", timezone_id="Asia/Seoul", **(dict(viewport=dict(width=360, height=780), device_scale_factor=2, is_mobile=True, has_touch=True, user_agent="Mozilla/5.0 (Linux; Android 14; SM-S921N) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/140.0.0.0 Mobile Safari/537.36") if mobile else dict(viewport=dict(width=1280, height=800))))
            async def fake(route): await route.fulfill(status=200, content_type="application/json", headers={"access-control-allow-origin": "*"}, body='{"value":1}')
            await c.route("**/countapi.mileshilliard.com/**", fake)
            async def own(route):
                f = Path(data) / route.request.url.split("?")[0].rsplit("/", 1)[-1]
                await (route.fulfill(status=200, content_type="application/json", headers={"access-control-allow-origin": "*"}, body=f.read_bytes()) if f.is_file() else route.continue_())
            if data: await c.route("**/raw.githubusercontent.com/**", own)
            return c

        async def twice(fn):                         # 한 번 삐끗한 것은 문제로 치지 않는다
            r = await fn()
            if not (r[0] if isinstance(r, tuple) else r): return r
            await asyncio.sleep(4)
            return await fn()

        async def one(p):
            o = res[p["id"]]
            for mobile in (False, True):
                c = await ctx_of(mobile)
                b, n = await twice(lambda: look(c, base, p, mobile, shots, strict))
                await c.close()
                o["mobile" if mobile else "pc"] = [x for x in b if x[0] not in KNOWN.get(p["id"], ())]
                o["notes"] += [x for x in n if x not in o["notes"] and x[0] not in KNOWN.get(p["id"], ())]
            if p["level"] == "hub":
                c = await ctx_of(False)
                o["hub"] = [x for x in await twice(lambda: in_hub(c, base, p)) if x[0] not in KNOWN.get(p["id"], ())]
                await c.close()

        if any(p["level"] == "home" for p in pages) or len(pages) == 1:
            c = await ctx_of(False)
            g = await c.new_page()
            try:
                await g.goto(base + "/?notour", wait_until="domcontentloaded", timeout=30000)
                listed = await g.evaluate("() => ALL.map(s => s.repo)")
            except Exception: listed = []
            await c.close()
        q = list(pages)
        async def worker():
            while q: await one(q.pop(0))
        await asyncio.gather(*[worker() for _ in range(min(workers, len(pages)))])
        await br.close()
    return res, listed


# ---------------------------------------------------------------- 자동 갱신 작업(GitHub Actions)
def api(path):
    h = dict(UA, Accept="application/vnd.github+json")
    tok = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    if tok: h["Authorization"] = "Bearer " + tok
    for k in range(3):
        try:
            with urllib.request.urlopen(urllib.request.Request("https://api.github.com" + path, headers=h), timeout=30) as r: return json.load(r)
        except urllib.error.HTTPError as e:
            if "Authorization" in h and e.code in (401, 403, 404): h.pop("Authorization"); continue   # 다른 저장소는 토큰 없이도 읽힌다
            if e.code in (403, 404, 429): raise
        except Exception: pass
        time.sleep(2 + 3 * k)
    raise RuntimeError("GitHub 응답 없음")


GRACE = dt.timedelta(hours=8)   # GitHub 무료 예약은 몇 시간씩 늦는다(2026-12-26에 약 5시간). 첫 예정에서 이만큼 지나야 '안 돌았다'고 본다


def cron_times(cron, start, end):
    """cron 한 줄이 start~end 사이에 도는 시각(UTC)"""
    f = cron.split()
    if len(f) != 5: return []
    def vals(x, lo, hi):
        out = set()
        for part in x.split(","):
            rng, _, step = part.partition("/")
            if rng == "*": a, b = lo, hi
            elif "-" in rng: a, b = map(int, rng.split("-"))
            else: a, b = int(rng), hi if step else int(rng)
            out |= set(range(a, b + 1, int(step or 1)))
        return out
    try: mi, ho, dom, mon, dow = (vals(x, *r) for x, r in zip(f, ((0, 59), (0, 23), (1, 31), (1, 12), (0, 7))))
    except ValueError: return []
    dow = {d % 7 for d in dow}
    out, d = [], start.replace(hour=0, minute=0, second=0, microsecond=0)
    while d <= end:
        by_dom, by_dow = d.day in dom, (d.weekday() + 1) % 7 in dow
        ok = (by_dom or by_dow) if f[2] != "*" and f[4] != "*" else (by_dom and by_dow)
        if d.month in mon and ok: out += [t for h in ho for m in mi if start <= (t := d.replace(hour=h, minute=m)) <= end]
        d += dt.timedelta(days=1)
    return out


def last_due(crons, now):
    """지금까지 끝났어야 할 가장 최근 갱신의 첫 예정 시각. 6시간 안에 이어지는 예정은 예비 실행으로 보고 한 묶음으로 센다.
    묶음의 마지막 예비 실행에서 GRACE가 지나야 '안 돌았다'고 본다. 첫 예정부터 세면 예비 실행이 아직 남았는데도 경보가 난다
    (2026-12-31·2027-01-01: 제안서 17:30 예정분이 8시간 20분쯤 늦게 돌아, 점검이 2~4분 먼저 돌며 헛경보)"""
    groups = []
    for t in sorted({t for c in crons for t in cron_times(c, now - dt.timedelta(days=9), now)}):
        if groups and t - groups[-1][-1] <= dt.timedelta(hours=6) and t - groups[-1][0] <= dt.timedelta(hours=12): groups[-1].append(t)
        else: groups.append([t])
    g = [x[0] for x in groups if x[-1] <= now - GRACE]
    return g[-1] if g else None


def jobs(pages):
    now, out = dt.datetime.now(dt.timezone.utc), []
    names = {p["id"].lower(): p["name"] for p in pages}
    ts = lambda s: dt.datetime.fromisoformat(s.replace("Z", "+00:00"))
    show = lambda t: t.astimezone(KST).strftime("%m-%d %H:%M")
    for repo in dict.fromkeys(p["repo"] for p in pages):
        try: flows = api(f"/repos/{OWNER}/{repo}/actions/workflows?per_page=100").get("workflows", [])
        except Exception as e:
            out.append(dict(repo=repo, name=names.get(repo.lower(), repo), ok=None, last="", msg=f"확인하지 못했습니다({str(e)[:40]})", link=""))
            continue
        for w in flows:
            if not w["path"].startswith(".github/workflows/") or w["state"] == "disabled_manually": continue
            nm = names.get(Path(w["path"]).stem.lower()) or (names.get(repo.lower()) if repo != HUB_REPO else None) or w["name"]
            row = dict(repo=repo, name=nm, job=w["name"], ok=True, last="", msg="", link=f"https://github.com/{OWNER}/{repo}/actions/workflows/{Path(w['path']).name}")
            try:
                with urllib.request.urlopen(urllib.request.Request(f"https://raw.githubusercontent.com/{OWNER}/{repo}/HEAD/{w['path']}", headers=UA), timeout=20) as r: yml = r.read().decode("utf-8", "replace")
                crons = re.findall(r"""^\s*-\s*cron:\s*['"]([^'"]+)['"]""", yml, re.M)
                if not crons: continue
                runs = api(f"/repos/{OWNER}/{repo}/actions/workflows/{w['id']}/runs?per_page=30").get("workflow_runs", [])
            except urllib.error.HTTPError as e:
                if e.code == 404: continue
                row.update(ok=None, msg=f"확인하지 못했습니다({e.code})"); out.append(row); continue
            except Exception as e: row.update(ok=None, msg=f"확인하지 못했습니다({str(e)[:40]})"); out.append(row); continue
            done = [r for r in runs if r["status"] == "completed" and r["conclusion"] not in ("cancelled", "skipped")]
            good = next((r for r in done if r["conclusion"] == "success"), None)
            due = last_due(crons, now)
            if good: row["last"] = ts(good["updated_at"]).astimezone(KST).strftime("%Y-%m-%d %H:%M")
            if w["state"] != "active": row.update(ok=False, msg="자동 갱신이 꺼져 있습니다(오래 쓰지 않아 GitHub가 끔)")
            # 몇 시간씩 이어 도는 작업(텔레그램 시황)은 예정보다 먼저 시작해 나중에 끝난다. 끝난 시각과 지금 도는 것까지 본다
            elif due and ts(w["created_at"]) < due and not (good and ts(good["updated_at"]) >= due) and not any(r["status"] == "in_progress" for r in runs):
                failed = done and done[0]["conclusion"] != "success" and ts(done[0]["created_at"]) >= due - dt.timedelta(minutes=10)
                row.update(ok=False, msg=f"{show(due)} 예정이던 갱신이 " + ("실패했습니다" if failed else "돌지 않았습니다") + (f". 마지막 성공 {show(ts(good['updated_at']))}" if good else ""))
                if failed: row["link"] = done[0]["html_url"]
            out.append(row)
    names = [j["name"] for j in out]                 # 한 페이지에 작업이 둘 이상이면 작업 이름을 붙여 구분한다
    for j in out:
        if names.count(j["name"]) > 1 and j.get("job"): j["name"] += f" ({j['job']})"
    return out


# ---------------------------------------------------------------- 결과
def report(res, joblist, extra, took):
    probs = [(o["name"], where, m) for o in res.values() for where, k in (("PC", "pc"), ("휴대폰", "mobile"), ("허브 안", "hub")) for _, m in o[k]]
    probs += [(j["name"], "자동 갱신", j["msg"]) for j in joblist if j["ok"] is False] + [("허브", "목록", x) for x in extra]
    L = [f"# SJ Market Desk 매일 점검: {'이상 없음' if not probs else f'문제 {len(probs)}건'}", "",
         f"{dt.datetime.now(KST):%Y-%m-%d %H:%M} · 페이지 {len(res)}곳 · 자동 갱신 {len(joblist)}건 · {took:.0f}초", ""]
    if probs: L += ["| 페이지 | 어디서 | 문제 |", "|---|---|---|"] + [f"| {a} | {b} | {c} |" for a, b, c in probs] + [""]
    un = [j for j in joblist if j["ok"] is None]
    if un: L += [f"확인하지 못한 자동 갱신 {len(un)}건: " + ", ".join(j["name"] for j in un), ""]
    notes = [(o["name"], "; ".join(m for _, m in o["notes"])) for o in res.values() if o["notes"]]
    if notes: L += ["<details><summary>고치면 좋은 점</summary>", "", "| 페이지 | 내용 |", "|---|---|"] + [f"| {a} | {b} |" for a, b in notes] + ["", "</details>", ""]
    return "\n".join(L), probs


def main():
    a = argparse.ArgumentParser(description="SJ Market Desk 점검")
    a.add_argument("--only", help="페이지 폴더·저장소 이름(쉼표로 여러 개)")
    a.add_argument("--local", help="작업본 폴더. 실제 사이트 대신 이 폴더의 파일로 점검")
    a.add_argument("--strict", action="store_true", help="새 페이지 기준: 주의도 문제로 본다")
    a.add_argument("--no-jobs", action="store_true", help="자동 갱신 작업은 보지 않는다")
    a.add_argument("--no-screens", action="store_true", help="화면은 보지 않는다")
    a.add_argument("--shots", help="화면 사진을 남길 폴더")
    a.add_argument("--data", help="아직 올리지 않은 자료 파일이 있는 폴더")
    a.add_argument("--out", help="result.json을 남길 폴더")
    a.add_argument("--workers", type=int, default=5)
    a = a.parse_args()
    t0 = time.time()
    root = Path(a.local or ROOT)
    pages = load_pages(root)
    if a.only:
        want = [x.strip().strip("/") for x in a.only.split(",")]
        known = {p["id"].lower(): p for p in pages}
        pages = [known.get(w.lower()) or dict(id=w, name=w, path=f"/{w}/", level="new", when="", repo=HUB_REPO) for w in want]
    if a.shots: Path(a.shots).mkdir(parents=True, exist_ok=True)
    base = serve(root) if a.local else LIVE
    res, listed = ({}, []) if a.no_screens else asyncio.run(screens(pages, base, a.shots, a.workers, a.data, a.strict))
    extra = []
    if listed and not a.only:
        doc, hub = {p["id"] for p in pages if p["level"] == "hub"}, set(listed)
        if hub - doc: extra.append("허브 목록에는 있는데 SITES.md에 없습니다: " + ", ".join(sorted(hub - doc)))
        if doc - hub: extra.append("SITES.md에는 있는데 허브 목록에 없습니다: " + ", ".join(sorted(doc - hub)))
    if a.strict:
        for o in res.values(): o["mobile"] += o["notes"]; o["notes"] = []
    joblist = [] if a.no_jobs or a.local else jobs(pages)
    md, probs = report(res, joblist, extra, time.time() - t0)
    print(md)
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as f: f.write(md + "\n")
    if a.out:
        Path(a.out).mkdir(parents=True, exist_ok=True)
        flat = lambda l: [m for _, m in l]
        data = dict(checked=f"{dt.datetime.now(KST):%Y-%m-%d %H:%M}", problems=len(probs), extra=extra, jobs=joblist,
                    pages=[dict(o, pc=flat(o["pc"]), mobile=flat(o["mobile"]), hub=flat(o["hub"]), notes=flat(o["notes"])) for o in res.values()])
        (Path(a.out) / "result.json").write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    sys.exit(1 if probs else 0)


if __name__ == "__main__":
    main()
