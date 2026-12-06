"""Adversarial synthetic ProseMirror campaign; frozen v0.2.5 runtime, offline."""
import argparse, hashlib, json, pathlib, random, tempfile, time
from playwright.sync_api import sync_playwright
from ibp_browser import INIT, copy, clipboard
from ibp_pm import BUNDLE, HTML, normal

LONG="x"*100000
def units(s): return len(s.encode("utf-16-le"))//2
def digest(s): return hashlib.sha256(s.encode()).hexdigest()

def run(engine):
    results=[]
    with tempfile.TemporaryDirectory() as td, sync_playwright() as pw:
        file=pathlib.Path(td)/"pm.html"
        file.write_text(HTML.replace('<button id="other">Other</button>',
          '<button id="other" style="position:fixed;top:4px;right:4px">Other</button>'
          '<button id="send" style="position:fixed;top:4px;right:100px">Send</button>')
          +'<script>document.querySelector("#send").addEventListener("click",()=>fixture.submits++);</script>',encoding="utf-8")
        browser=getattr(pw,engine).launch(headless=False)
        page=browser.new_page()
        page.add_init_script(INIT)
        page.route("http://**/*",lambda r:r.abort())
        page.route("https://**/*",lambda r:r.abort())
        def state(): return page.evaluate("window.pmFixture.snapshot()")
        def events(): return page.evaluate("()=>({...fixture,status:window.__ibpStatus})")
        def reset(initial=""):
            page.goto(file.as_uri());page.add_script_tag(path=str(BUNDLE))
            page.evaluate("s=>pmFixture.reset(s)",initial)
            assert state()["text"]==initial and state()["selectionAtEnd"]
        def arm():
            page.keyboard.press("Control+Alt+v")
            page.wait_for_function("window.__ibpStatus.includes('Armed')",timeout=4000)
        def paste(raw,armed=True):
            copy(raw)
            if armed: arm()
            page.keyboard.press("Control+v")
        def stop():
            page.wait_for_function("window.__ibpStatus.includes('Stopped:')",timeout=6000)
        def done():
            page.wait_for_function("window.__ibpStatus.includes('Verified ') || window.__ibpStatus.includes('Stopped:') || window.__ibpStatus.includes('Unsupported payload')",timeout=60000)
        def assert_model(expected):
            m=state()
            assert m["text"]==expected and m["roundTrip"]==expected, {
              "expectedUnits":units(expected),"modelUnits":units(m["text"]),
              "expectedHash":digest(expected),"modelHash":digest(m["text"]),"jsonHash":digest(m["roundTrip"])}
        def complete(raw,initial="",reuse=False):
            if not reuse: reset(initial)
            previous=events()
            paste(raw);done()
            f=events()
            assert "Verified " in f["status"],f
            assert_model(initial+normal(raw))
            assert state()["selectionAtEnd"]
            assert f["pastes"]==previous["pastes"] and f["attachments"]==previous["attachments"] and f["submits"]==previous["submits"],f
            assert clipboard()==raw,"clipboard changed"
        def trial(name,fn,kind="required"):
            started=time.monotonic()
            try:
                fn()
                results.append({"case":name,"kind":kind,"status":"PASS","seconds":round(time.monotonic()-started,3)})
            except Exception as exc:
                details={}
                try:
                    m=state();f=events()
                    details={"modelUnits":units(m["text"]),"modelHash":digest(m["text"]),"changes":m["changes"],
                             "pastes":f["pastes"],"attachments":f["attachments"],"submits":f["submits"],"ibpStatus":f["status"]}
                except Exception: pass
                results.append({"case":name,"kind":kind,"status":"FAIL","error":str(exc)[:350],**details})
            print(json.dumps(results[-1]),flush=True)
        def ordinary(n,armed):
            reset();paste("a"*n,armed)
            if n<=9999:
                page.wait_for_function(f"pmFixture.snapshot().text.length==={n}",timeout=6000)
                assert_model("a"*n);assert events()["attachments"]==0
                assert events()["pastes"]==1
            elif not armed:
                assert events()["attachments"]==1;assert_model("")
            else:
                done();assert_model("a"*n);assert events()["attachments"]==0
        for n in [1,9998,9999,10000,10001]:
            for armed in [False,True]:
                trial(f"ordinary-boundary-{n}-armed-{armed}",lambda n=n,a=armed:ordinary(n,a))
        for n in [19998,19999,24999,25000,25001,29997,59994,249999,250000]:
            trial(f"exact-length-{n}",lambda n=n:complete("a"*n))
        payloads={
          "leading-trailing-spaces":"  "+"abc "*3500+"  ",
          "all-spaces":" "*12000,
          "all-tabs":"\t"*12000,
          "blank-lines-leading":"\n\n"+"abc\n\n"*2300,
          "mixed-cr-lf":("alpha\rbravo\r\ncharlie\n\t"*550)+"\r",
          "nbsp-narrow-nbsp":("a\u00a0b\u202fc \u00a0"*1700),
          "zero-width-bom":("\ufeffa\u200b\u200c\u200d\u2060b "*1500),
          "unicode-line-separators":("a\u2028b\u2029c"*2300),
          "bidi-cjk":("漢字 عربى \u2067ABC\u2069 עברית "*600),
          "decomposed-astral":("e\u0301😀👩‍💻𐐀 "*1000),
          "surrogate-boundary":"a"*9998+"😀"+"b"*10000,
          "fences-markdown":("### H\n\n"+chr(96)*3+"cpp\n\tint x = 0;  \n"+chr(96)*3+"\n\n")*420,
          "minified-json":json.dumps([{"i":i,"v":"α😀"} for i in range(1000)],ensure_ascii=False,separators=(",",":")),
          "trailing-64-LF":"a"*12000+"\n"*64,
        }
        for name,payload in payloads.items():trial(name,lambda p=payload:complete(p))
        rng=random.Random(0x1B5025)
        atoms=["alpha ","  ","\t","αβ","😀","e\u0301","漢字","  // x\n","abc\n\n","{}\n","- [ ] test\n"]
        for i in range(10):
            payload="x"*(9979+i)+''.join(rng.choice(atoms) for _ in range(650+17*i))+("\n"*(i%4))
            trial(f"seeded-mixed-{i:02d}",lambda p=payload:complete(p))
        def oversize(initial,raw):
            reset(initial);paste(raw);done()
            assert "Unsupported payload" in events()["status"],events()
            assert_model(initial);assert events()["pastes"]==0 and events()["attachments"]==0
            assert clipboard()==raw
        trial("reject-250001-before-write",lambda:oversize("","a"*250001))
        trial("reject-aggregate-overflow",lambda:oversize("z"*500,"a"*249501))
        def repeated():
            reset()
            a="first\n"+"x"*12000+"\n\n";b="second\n"+"y"*13000+"\n";c="third\n"+"z"*14000
            complete(a,reuse=True);complete(b,a,reuse=True);complete(c,a+b,reuse=True)
        trial("three-invocations-same-draft",repeated)
        def selection(mid=False):
            reset("unchanged draft")
            page.evaluate("""mid=>{let n=document.querySelector('#prompt-textarea p').firstChild,r=document.createRange();r.setStart(n,2);r.setEnd(n,mid?2:7);let s=getSelection();s.removeAllRanges();s.addRange(r)}""",mid)
            page.keyboard.press("Control+Alt+v")
            page.wait_for_function("window.__ibpStatus.includes('Focus the end')",timeout=4000)
            assert_model("unchanged draft")
        trial("middle-caret-refused",lambda:selection(True))
        trial("selection-refused",lambda:selection(False))
        def stale():
            reset("prior");copy(LONG);arm()
            page.evaluate("pmFixture.reset('new prior')")
            page.keyboard.press("Control+v");stop()
            assert_model("new prior");assert events()["attachments"]==0
        trial("arm-to-paste-stale-draft",stale)
        def disarmed(key):
            reset();copy(LONG);arm();page.keyboard.press(key)
            page.wait_for_function("window.__ibpStatus.includes('Disarmed')",timeout=4000)
            page.keyboard.press("Control+v")
            assert events()["pastes"]==1 and events()["attachments"]==1
        trial("escape-disarms-normal-paste",lambda:disarmed("Escape"))
        trial("typing-disarms-normal-paste",lambda:disarmed("a"))
        def interrupt(action):
            reset();paste(LONG)
            page.wait_for_function("pmFixture.snapshot().changes>0",timeout=5000)
            action();stop()
            first=state()["text"];time.sleep(.3)
            assert state()["text"]==first,"writes after cancellation"
            assert len(first)<len(LONG),"operation completed before cancellation"
            assert events()["submits"]==0,events()
            assert clipboard()==LONG
        trial("escape-during-insertion",lambda:interrupt(lambda:page.keyboard.press("Escape")))
        trial("enter-during-insertion",lambda:interrupt(lambda:page.keyboard.press("Enter")))
        trial("typing-during-insertion",lambda:interrupt(lambda:page.keyboard.press("a")))
        trial("re-arm-during-insertion",lambda:interrupt(lambda:page.keyboard.press("Control+Alt+v")))
        trial("second-paste-during-insertion",lambda:interrupt(lambda:page.keyboard.press("Control+v")))
        trial("focus-loss-during-insertion",lambda:interrupt(lambda:page.locator("#other").click()))
        # Explicit user action; report whether busy-operation safety prevents a partial send.
        trial("send-button-click-while-busy",lambda:interrupt(lambda:page.locator("#send").click()),"safety")
        def replace_model():
            reset();paste(LONG)
            page.wait_for_function("pmFixture.snapshot().changes>0",timeout=5000)
            page.evaluate("pmFixture.reset('external replacement')")
            stop();assert_model("external replacement")
            time.sleep(.25);assert_model("external replacement")
        trial("concurrent-model-replacement",replace_model)
        def external_copy():
            reset();paste(LONG)
            page.wait_for_function("pmFixture.snapshot().changes>0",timeout=5000)
            copy("newer external clipboard");done()
            assert "Verified " in events()["status"],events()
            assert_model(LONG);assert clipboard()=="newer external clipboard"
        trial("newer-external-clipboard-preserved",external_copy)
        def mid_operation_move():
            reset();paste(LONG)
            page.wait_for_function("pmFixture.snapshot().changes>0",timeout=5000)
            page.evaluate("""()=>{const e=document.querySelector('#prompt-textarea'),r=document.createRange();r.setStart(e.firstChild.firstChild,1);r.collapse(true);const s=getSelection();s.removeAllRanges();s.addRange(r)}""")
            stop()
            first=state()["text"];time.sleep(.25);assert state()["text"]==first and len(first)<len(LONG)
        trial("mid-operation-caret-move",mid_operation_move)
        def long_line_plan_limit():
            reset();raw="a"*12000+"\n"*257;paste(raw);done()
            if engine=="firefox":
                assert "unsupported-insertion-plan" in events()["status"],events()
                assert_model("");assert clipboard()==raw
            else:
                assert "Verified " in events()["status"],events();assert_model(raw)
        trial("explicit-terminal-LF-plan-ceiling",long_line_plan_limit)
        print(json.dumps({"engine":engine,"version":browser.version,"runtime":"frozen v0.2.5","cases":results},indent=2),flush=True)
        browser.close()
        if any(r["status"]=="FAIL" for r in results):raise SystemExit(1)

if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("engine",choices=["firefox","chromium"]);run(p.parse_args().engine)
