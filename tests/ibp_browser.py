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
};""" + "\n" + CORE + "\n" + CONTENT + "\nwindow.__project = e => {const s=getSelection();return IBPCore.project(e,IBPCore.terminalPadding(e,s.anchorNode,s.anchorOffset));};"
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
        def reset(initial="", plain=False, inside=False, structured=False):
            page.goto(file.as_uri())
            e=page.locator("#prompt-textarea")
            if initial:
                if structured:
                    e.evaluate("""(e,s)=>{e.replaceChildren(...s.split('\\n').map(line=>{
                        const p=document.createElement('p');
                        if(line)p.textContent=line;
                        else {const br=document.createElement('br');br.className='ProseMirror-trailingBreak';p.append(br)}
                        return p;
                    }));}""",initial)
                else:
                    e.evaluate("(e,s)=>{e.replaceChildren(document.createTextNode(s));}",initial)
            elif plain:
                e.evaluate("e=>e.replaceChildren()")
            e.focus()
            page.evaluate("""()=>{let e=document.querySelector('#prompt-textarea');let r=document.createRange();r.selectNodeContents(e);r.collapse(false);let s=getSelection();s.removeAllRanges();s.addRange(r);}""")
            if inside:
                e.evaluate("""e=>{const r=document.createRange(),p=e.lastChild;
                    r.selectNodeContents(p);r.collapse(!p.textContent);
                    const s=getSelection();s.removeAllRanges();s.addRange(r);}""")
            return e
        def state():
            return page.evaluate("""()=>{
              const e=document.querySelector('#prompt-textarea'),s=getSelection();
              let projection=null,projectionError=null;
              try {projection=window.__project(e)}catch(err){projectionError=String(err)}
              // Only synthetic fixture data. Do not use this diagnostic on live chats.
              return {...fixture,status:window.__ibpStatus,dom:{
                children:[...e.childNodes].slice(0,8).map(n=>({tag:n.nodeName,length:n.textContent.length,
                  first:n.firstChild?.nodeName,last:n.lastChild?.nodeName})),
                textLength:e.textContent.length, projectedLength:projection?.length,
                projectedHead:projection?.slice(0,24), projectedTail:projection?.slice(-24),
                projectionError,caretNode:s?.anchorNode?.nodeName,caretOffset:s?.anchorOffset,
                htmlHead:e.innerHTML.slice(0,120),htmlTail:e.innerHTML.slice(-120)
              }};
            }""")
        def arm():
            page.keyboard.press("Control+Alt+v")
            page.wait_for_function("window.__ibpStatus.includes('Armed')",timeout=5000)
        def paste(text, use_ibp=True):
            copy(text)
            if use_ibp: arm()
            page.keyboard.press("Control+v")
        def complete(text, initial="",plain=False,inside=False,structured=False):
            e=reset(initial,plain,inside,structured)
            paste(text)
            page.wait_for_function("window.__ibpStatus.includes('Verified ') || window.__ibpStatus.includes('Stopped:')",timeout=30000)
            s=state()
            assert "Verified " in s["status"], s
            assert s["attachments"]==0 and s["pastes"]==0 and s["submits"]==0 and s["inputEvents"]>0,s
            assert e.evaluate("e=>window.__project(e)")==initial+text, "full draft differs"
            assert clipboard()==text, "system clipboard changed"
            # Independent native text witness: select the entire editor, not
            # the production projector's reconstructed text. Record exact
            # native serialization for terminal-newline cases.
            if text.endswith("\n"):
                e.evaluate("""e=>{const r=document.createRange();r.selectNodeContents(e);
                    const s=getSelection();s.removeAllRanges();s.addRange(r);}""")
                page.keyboard.press("Control+c")
                observed=clipboard()
                expected=initial+text
                if observed!=expected:
                    # An independently generated paragraph document is the
                    # native browser copy control. Do not use the IBP projector
                    # or the inserted DOM to construct it. This is an attribution
                    # witness, not an exemption from the raw-copy gate.
                    e.evaluate("""(e,source)=>{
                      const control=document.createElement('div');
                      control.id='ibp-copy-control';control.contentEditable='true';
                      control.style.cssText='white-space:pre-wrap;width:800px;min-height:100px';
                      for(const line of source.split('\\n')){
                        const p=document.createElement('p');
                        if(line)p.textContent=line;else p.append(document.createElement('br'));
                        control.append(p);
                      }
                      e.after(control);control.focus();
                      const r=document.createRange();r.selectNodeContents(control);
                      const s=getSelection();s.removeAllRanges();s.addRange(r);
                    }""",expected)
                    page.keyboard.press("Control+c")
                    control=clipboard()
                    page.locator("#ibp-copy-control").evaluate("e=>e.remove()")
                    raise AssertionError(("native clipboard round-trip mismatch",len(observed),len(expected),
                                          "independent paragraph control",len(control),
                                          "controlMatchesObserved",control==observed,
                                          "controlMatchesExpected",control==expected))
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
          ("inside-empty-paragraph","v"*25000,"",False,True),
          ("structured-append","w"*25000,"prior\nlast",False,False,True),
          ("structured-trailing-empty","k"*25000,"prior\n",False,False,True),
          ("exact-250000","m"*250000,"",False),
          ("chunk-boundary-newline","t"*9998+"\n"+"u"*9998+"\n"+"v"*10000+"\n","",False),
          ("double-terminal-newline","x"*25000+"\n\n","",False),
          ("triple-terminal-newline","y"*25000+"\n\n\n","",False),
        ]
        results=[]
        for name,text,initial,plain,*extra in cases:
            started=time.monotonic()
            try:
                complete(text,initial,plain,*extra)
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
