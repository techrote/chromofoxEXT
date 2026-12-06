"""Independent ProseMirror model witness using real browser editing and clipboard.
No live service, no credentials, no network access during the browser test.
Build tests/pm-fixture/bundle.js first; run with xvfb-run -a.
"""
import argparse
import json
import pathlib
import tempfile
import time
from playwright.sync_api import sync_playwright
from ibp_browser import INIT, copy, clipboard

ROOT=pathlib.Path(__file__).resolve().parents[1]
BUNDLE=ROOT/"tests/pm-fixture/bundle.js"
HTML="""<!doctype html><meta charset=utf-8>
<style>
#prompt-textarea {white-space:pre-wrap; min-height:100px; width:800px; border:1px solid gray; overflow-wrap:anywhere;}
#prompt-textarea p {margin:0;}
</style>
<div id="mount"></div><button id="other">Other</button>
<script>
window.fixture={pastes:0,attachments:0,submits:0,inputs:0};
window.addEventListener('paste',e=>{
 fixture.pastes++;
 if(e.clipboardData.getData('text/plain').length>=10000){
   fixture.attachments++;e.preventDefault();e.stopImmediatePropagation();
 }
},true);
window.addEventListener('input',()=>fixture.inputs++,true);
</script>"""

def normal(s):
    return s.replace("\r\n","\n").replace("\r","\n")

def run(engine):
    assert BUNDLE.exists(), "Build test-only ProseMirror bundle first"
    with tempfile.TemporaryDirectory() as temp, sync_playwright() as pw:
        fixture_file=pathlib.Path(temp)/"pm.html"
        fixture_file.write_text(HTML,encoding="utf-8")
        browser=getattr(pw,engine).launch(headless=False)
        page=browser.new_page()
        page.add_init_script(INIT)
        # All browser document/resource traffic is local. Reject external traffic.
        page.route("http://**/*",lambda route:route.abort())
        page.route("https://**/*",lambda route:route.abort())
        def reset(initial=""):
            page.goto(fixture_file.as_uri())
            page.add_script_tag(path=str(BUNDLE))
            page.evaluate("s=>window.pmFixture.reset(s)",initial)
            page.wait_for_function("document.activeElement?.id==='prompt-textarea'")
            model=page.evaluate("window.pmFixture.snapshot()")
            assert model["text"]==initial and model["roundTrip"]==initial
            assert model["selectionAtEnd"]
        def arm_and_paste(text):
            copy(text)
            page.keyboard.press("Control+Alt+v")
            page.wait_for_function("window.__ibpStatus.includes('Armed')",timeout=5000)
            page.keyboard.press("Control+v")
        def measure(expected):
            m=page.evaluate("window.pmFixture.snapshot()")
            f=page.evaluate("()=>({...fixture,status:window.__ibpStatus})")
            # Compact diagnostics; text is synthetic but never print whole drafts.
            return m,f,{"modelLength":len(m["text"]),"expectedLength":len(expected),
              "jsonRoundTripLength":len(m["roundTrip"]),"changes":m["changes"],
              "transactions":m["transactions"],"blocks":m["blocks"],
              "selectionAtEnd":m["selectionAtEnd"],"ibpStatus":f["status"],
              "pastes":f["pastes"],"attachments":f["attachments"],"submits":f["submits"],
              "modelMatches":m["text"]==expected,"jsonMatches":m["roundTrip"]==expected}
        # Control: a real ordinary paste takes the fixture's ordinary path.
        reset()
        copy("small ordinary paste")
        page.keyboard.press("Control+v")
        page.wait_for_function("window.pmFixture.snapshot().text==='small ordinary paste'")
        assert page.evaluate("fixture.pastes")==1
        reset()
        copy("a"*10000)
        page.keyboard.press("Control+v")
        assert page.evaluate("fixture.attachments")==1
        assert page.evaluate("window.pmFixture.snapshot().text")=="" 
        # Explicit long-paste witnesses. Construct realistic lines independently.
        realistic="\n".join(f"## {i:04d} — Requirement / qualification: preserve all constraints and source identity.\n    code_{i:04d} = \"αβ😀\"  " for i in range(310))+"\n"
        cases=[
          ("ascii-25000","a"*25000,""),
          ("ascii-59994","b"*59994,""),
          ("ascii-100000","c"*100000,""),
          ("ascii-250000","d"*250000,""),
          ("markdown-620-lines",realistic,""),
          ("unicode-tabs",("👩‍💻é\tαβ  "*2400),""),
          ("structured-append","q"*25000,"first\n\nprior line\n"),
          ("boundary-newlines","x"*9998+"\n"+"y"*9998+"\n"+"z"*10000+"\n",""),
          ("double-trailing","r"*25000+"\n\n",""),
          ("triple-trailing","s"*25000+"\n\n\n",""),
          ("crlf",("heading\r\n  code\t\r\n\r\n"*1200),""),
        ]
        results=[]
        for name,text,initial in cases:
            start=time.monotonic()
            expected=initial+normal(text)
            try:
                reset(initial)
                arm_and_paste(text)
                page.wait_for_function("window.__ibpStatus.includes('Verified ') || window.__ibpStatus.includes('Stopped:')",timeout=120000)
                m,f,detail=measure(expected)
                assert "Verified " in f["status"], detail
                assert m["text"]==expected and m["roundTrip"]==expected, detail
                assert m["changes"]>0 and m["selectionAtEnd"],detail
                assert f["pastes"]==0 and f["attachments"]==0 and f["submits"]==0,detail
                assert clipboard()==text,"original clipboard changed"
                results.append({"case":name,"status":"PASS","seconds":round(time.monotonic()-start,3),**detail})
            except Exception as exc:
                try: _,_,detail=measure(expected)
                except Exception: detail={}
                try:
                    detail["domShape"]=page.evaluate("""()=>{
                      const e=document.querySelector('#prompt-textarea'),s=getSelection();
                      let projection;
                      try {projection={length:window.__project(e).length}} catch(err){projection={error:String(err)}}
                      const nodes={}; for(const n of e.querySelectorAll('*')){
                        const key=n.tagName+':'+n.className+':'+(n.getAttribute('contenteditable')||'');
                        nodes[key]=(nodes[key]||0)+1;
                      }
                      const last=e.lastChild;
                      return {projection,nodes,caret:s.anchorNode?.nodeName,offset:s.anchorOffset,
                        lastChildren:[...(last?.childNodes||[])].slice(-8).map(n=>({tag:n.nodeName,
                          cls:n.className||'',length:n.textContent.length,html:n.nodeType===1?n.outerHTML.slice(0,100):''}))};
                    }""")
                except Exception: pass
                results.append({"case":name,"status":"FAIL","error":str(exc)[:350],**detail})
        reset()
        arm_and_paste("j"*100000)
        page.wait_for_function("window.pmFixture.snapshot().changes>0",timeout=5000)
        page.keyboard.press("Enter")
        page.wait_for_function("window.__ibpStatus.includes('Stopped:')",timeout=5000)
        assert page.evaluate("fixture.submits")==0
        assert clipboard()=="j"*100000
        print(json.dumps({"engine":engine,"version":browser.version,"witness":"independent ProseMirror document model",
                          "cases":results,"enterCancellation":"PASS"},indent=2))
        browser.close()
        if any(r["status"]!="PASS" for r in results):raise SystemExit(1)

if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("engine",choices=["chromium","firefox"])
    run(parser.parse_args().engine)
