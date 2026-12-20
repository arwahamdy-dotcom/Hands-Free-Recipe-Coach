"""Real-flow check: visits to Browse separated by opening a recipe, driven only by the page's own 1.5 s tick.

    python eyegaze/test_layout_real_flow.py
"""
import sys, threading, types
from pathlib import Path
ROOT=Path(__file__).resolve().parent.parent; sys.path.insert(0,str(ROOT/"integration"))
try:
    import websockets
except ImportError:
    stub=types.ModuleType("websockets"); stub.ConnectionClosed=Exception; sys.modules["websockets"]=stub
import config as C, hub as hubmod
from playwright.sync_api import sync_playwright
C.HTTP_PORT=18079; s=hubmod.Hub().make_http(); threading.Thread(target=s.serve_forever,daemon=True).start()
CARDS="#online-recipe-cards > .grid > .card"
with sync_playwright() as p:
    b=p.chromium.launch(); pg=b.new_context(viewport={"width":1280,"height":900}).new_page()
    errs=[]; pg.on("pageerror",lambda e:errs.append(str(e)))
    pg.goto("http://127.0.0.1:18079/"); pg.wait_for_function("typeof loadUser==='function'")
    pg.evaluate("loadUser('Guest')"); pg.evaluate("go('browse')")
    pg.wait_for_selector(CARDS); pg.wait_for_timeout(1700)
    order=lambda: pg.evaluate(f"Array.from(document.querySelectorAll('{CARDS}')).map(e=>e.querySelector('b').textContent.trim())")
    ORIG=order(); print("Before:",ORIG)
    for visit in range(1,5):
        pg.evaluate("""() => { const r=document.querySelectorAll('%s')[2].getBoundingClientRect();
           let t=(window.__simT=Math.max(window.__simT||0,performance.now())+1000);
           for(let i=0;i<60;i++){t+=50; window.dispatchEvent(new CustomEvent('hfrc:gaze-sample',{detail:{t,x:r.left+r.width/2+(Math.random()-.5)*100,y:r.top+r.height/2+(Math.random()-.5)*50,valid:true,src:'hub'}}));}
           window.__simT=t; }""" % CARDS)
        pg.evaluate("go('details', %d)" % (visit % 3))      # open a recipe: S.cur changes
        pg.wait_for_timeout(1800)                            # the page's own tick closes the visit
        pg.evaluate("go('browse')"); pg.wait_for_selector(CARDS); pg.wait_for_timeout(1800)
        print(f"after visit {visit}:", order()[:4], "| key:", pg.evaluate("GazeAdaptiveLayout.state.pageKey"))
    ok=[order()[0]==ORIG[2], not errs]
    print("  [%s] most-viewed card is first after 3 visits that each end by opening a recipe"%("PASS" if ok[0] else "FAIL"))
    print("  [%s] no page errors"%("PASS" if ok[1] else "FAIL"))
    print("%d/2 passed"%sum(ok))
    print("keys:", pg.evaluate("Object.keys(localStorage).filter(k=>k.startsWith('hfrc_layout_Guest'))"))
    print("errors:", errs)
    b.close()
