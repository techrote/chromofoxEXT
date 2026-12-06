"""Offline browser fixture qualification. Real keyboard paste; never contacts ChatGPT.
Requires Playwright, Xvfb and xclip. Run: xvfb-run -a python tests/ibp_browser.py firefox
"""
import argparse
import json
import pathlib
import subprocess
import tempfile
import time
from playwright.sync_api import sync_playwright

ROOT = pathlib.Path(__file__).resolve().parents[1]
CORE = (ROOT / "firefox/ibp/core.js").read_text(encoding="utf-8")
CONTENT = (ROOT / "firefox/ibp/content.js").read_text(encoding="utf-8")
# Add a test-only observer for closed-shadow status; never included in shipped scripts.
INIT = """window.__ibpStatus = '';
const originalAttach = Element.prototype.attachShadow;
Element.prototype.attachShadow = function(init) {
 const result = originalAttach.call(this, init);
 if (this.hasAttribute('data-chromofox-ibp-status')) {
  new MutationObserver(()=>{window.__ibpStatus=result.textContent;}).observe(result,{subtree:true,childList:true,characterData:true});
 }
 return result;
};""" + "\n" + CORE + "\n" + CONTENT + "\nwindow.__project = e => IBPCore.project(e);"
HTML = """<!doctype html><meta charset=utf-8>
<style>#prompt-textarea{white-space:pre-wrap; min-height:100px; width:800px; border:1px solid gray;}</style>
<div id="prompt-textarea" contenteditable="true"><p><br></p></div>
<button id="other">Other</button>
<script>
window.fixture = {pastes:0, attachments:0, submits:0, inputEvents:0};
window.addEventListener('paste',e=>{
  fixture.pastes++;
  if(e.clipboardData.getData('text/plain').length>=10000) {
    fixture.attachments++;e.preventDefault();
  }
},true);
document.querySelector('#prompt-textarea').addEventListener('input',()=>fixture.inputEvents++);
document.querySelector('#prompt-textarea').addEventListener('keydown',e=>{
 if(e.key==='Enter') {fixture.submits++;e.preventDefault();}
});
</script>"""

def copy(text):
    subprocess.run(["xclip","-selection","clipboard","-in"], input=text.encode(), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True)
def clipboard():
    return subprocess.check_output(["xclip","-selection","clipboard","-out"]).decode()

def run(engine, executable=None):
    with tempfile.TemporaryDirectory() as tmp, sync_playwright() as pw:
        file=pathlib.Path(tmp)/"fixture.html"
        file.write_text(HTML,encoding="utf-8")
        launch={"headless":False}
        if executable: launch["executable_path"]=executable
        browser=getattr(pw,engine).launch(**launch)
        page=browser.new_page()
        page.add_init_script(INIT)
        def reset(initial="", plain=False):
            page.goto(file.as_uri())
            e=page.locator("#prompt-textarea")
            if initial:
                e.evaluate("(e,s)=>{e.replaceChildren(document.createTextNode(s));}",initial)
            elif plain:
                e.evaluate("e=>e.replaceChildren()")
            e.focus()
            page.evaluate("""()=>{let e=document.querySelector('#prompt-textarea');let r=document.createRange();r.selectNodeContents(e);r.collapse(false);let s=getSelection();s.removeAllRanges();s.addRange(r);}""")
            return e
        def state():
            return page.evaluate("()=>({...fixture,status:window.__ibpStatus})")
        def arm():
            page.keyboard.press("Control+Alt+v")
            page.wait_for_function("window.__ibpStatus.includes('Armed')",timeout=5000)
        def paste(text, use_ibp=True):
            copy(text)
            if use_ibp: arm()
            page.keyboard.press("Control+v")
        def complete(text, initial="",plain=False):
            e=reset(initial,plain)
            paste(text)
            page.wait_for_function("window.__ibpStatus.includes('Verified ') || window.__ibpStatus.includes('Stopped:')",timeout=30000)
            s=state()
            assert "Verified " in s["status"], s
            assert s["attachments"]==0 and s["pastes"]==0 and s["submits"]==0 and s["inputEvents"]>0,s
            assert e.evaluate("e=>window.__project(e)")==initial+text, "full draft differs"
            assert clipboard()==text, "system clipboard changed"
        # Baseline fixture threshold and unarmed paste.
        reset();paste("A"*9999,False)
        assert state()["pastes"]==1 and state()["attachments"]==0
        reset();paste("A"*10000,False)
        assert state()["pastes"]==1 and state()["attachments"]==1
        cases=[
          ("ascii-25000","a"*25000,"",False),
          ("ascii-59994","b"*59994,"",False),
          ("ascii-100000","c"*100000,"",False),
          ("append","d"*25000,"initial: ",False),
          ("unicode","👩‍💻é\t".encode().decode()*2400,"",False),
          ("multiline",("heading\n\n  code\tindent\n"*1250),"",False),
          ("mixed-root","first\n\n"+"z"*25000+"\nlast\n","",True),
        ]
        results=[]
        for name,text,initial,plain in cases:
            started=time.monotonic()
            try:
                complete(text,initial,plain)
                results.append({"case":name,"status":"PASS","seconds":round(time.monotonic()-started,3)})
            except Exception as exc:
                results.append({"case":name,"status":"FAIL","error":str(exc)[:400],"fixture":state()})
        # An end-of-text position before an empty final paragraph is not draft end.
        e=reset()
        e.evaluate("e=>e.innerHTML='<p>first</p><p><br></p>'")
        e.focus()
        page.evaluate("""()=>{let e=document.querySelector('#prompt-textarea');let r=document.createRange();r.setStart(e.firstChild.firstChild,5);r.collapse(true);let s=getSelection();s.removeAllRanges();s.addRange(r);}""")
        page.keyboard.press("Control+Alt+v")
        page.wait_for_function("window.__ibpStatus.includes('Focus the end')",timeout=5000)
        assert e.evaluate("e=>window.__project(e)")=="first\n"
        # Enter during a multi-chunk operation must cancel, not reach submit handler.
        reset();paste("q"*100000)
        page.wait_for_function("fixture.inputEvents>0",timeout=5000)
        page.keyboard.press("Enter")
        page.wait_for_function("window.__ibpStatus.includes('Stopped:')",timeout=5000)
        assert state()["submits"]==0, state()
        assert clipboard()=="q"*100000
        print(json.dumps({"engine":engine,"version":browser.version,"cases":results,"enterCancellation":"PASS"},indent=2))
        browser.close()
        if any(r["status"]!="PASS" for r in results): raise SystemExit(1)

if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("engine",choices=["chromium","firefox"])
    parser.add_argument("--executable")
    args=parser.parse_args()
    run(args.engine,args.executable)
