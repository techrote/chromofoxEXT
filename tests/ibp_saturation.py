"""IBP saturation: offline browser lifecycle, verifier and native-edit differential.
Run against the frozen v0.2.5 runtime. No live service, no private prompts.
"""
import argparse,hashlib,itertools,json,pathlib,tempfile,time
from playwright.sync_api import sync_playwright
from ibp_browser import INIT,copy,clipboard
from ibp_pm import BUNDLE,HTML,normal

def digest(s):return hashlib.sha256(s.encode()).hexdigest()
LONG="x"*100000
def main(engine,group):
    results=[]
    with tempfile.TemporaryDirectory() as td,sync_playwright() as pw:
        f=pathlib.Path(td)/"pm.html"
        form='<form id="sendform"><button id="send" type="submit">Send</button></form><div id="attachment-state"></div>'
        f.write_text(HTML.replace('<button id="other">Other</button>', '<button id="other">Other</button>'+form)
          +'<script>document.getElementById("sendform").addEventListener("submit",e=>{e.preventDefault();fixture.submits++});</script>',encoding="utf-8")
        browser=getattr(pw,engine).launch(headless=False)
        context=browser.new_context()
        page=context.new_page()
        page.add_init_script(INIT+"\nwindow.__auditProject = e => IBPCore.project(e);")
        page.route("http://**/*",lambda r:r.abort())
        page.route("https://**/*",lambda r:r.abort())
        def model():return page.evaluate("pmFixture.snapshot()")
        def events():return page.evaluate("()=>({...fixture,status:window.__ibpStatus})")
        def reset(initial=""):
            page.goto(f.as_uri());page.add_script_tag(path=str(BUNDLE));page.evaluate("s=>pmFixture.reset(s)",initial)
            assert model()["text"]==initial and model()["roundTrip"]==initial
        def arm():
            page.keyboard.press("Control+Alt+v")
            page.wait_for_function("window.__ibpStatus.includes('Armed')",timeout=4000)
        def paste(s=LONG):
            copy(s);arm();page.keyboard.press("Control+v")
        def wait_done():
            page.wait_for_function("window.__ibpStatus.includes('Verified ')||window.__ibpStatus.includes('Stopped:')||window.__ibpStatus.includes('Unsupported payload')",timeout=20000)
        def busy():
            page.wait_for_function("pmFixture.snapshot().changes>0",timeout=5000)
        def stop():
            page.wait_for_function("window.__ibpStatus.includes('Stopped:')",timeout=6000)
        def exact(s):
            m=model()
            assert m["text"]==s and m["roundTrip"]==s,{"expected":len(s),"actual":len(m["text"]),"expectedSha":digest(s),"observedSha":digest(m["text"])}
        def record(name,fn,kind="gate"):
            start=time.monotonic()
            try:
                detail=fn() or {}
                row={"case":name,"kind":kind,"status":"PASS",**detail}
            except Exception as exc:
                detail={}
                try:
                    m=model();ev=events()
                    detail={"modelLength":len(m["text"]),"modelSha":digest(m["text"]),"changes":m["changes"],"events":ev}
                except Exception:pass
                row={"case":name,"kind":kind,"status":"FAIL","error":str(exc)[:350],**detail}
            row["seconds"]=round(time.monotonic()-start,3)
            results.append(row);print(json.dumps(row),flush=True)
        def stable_partial():
            stop();a=model()["text"];page.wait_for_timeout(250)
            assert a==model()["text"] and len(a)<len(LONG)
            assert clipboard()==LONG
        if group=="lifecycle":
            def navigate_busy():
                reset();paste();busy()
                page.evaluate("location.hash='fixture-navigation'")
                stable_partial();assert events()["submits"]==0
            record("same-document-navigation-mid-operation",navigate_busy)
            def navigate_armed():
                reset("before");copy(LONG);arm()
                page.evaluate("location.hash='fixture-navigation'")
                page.keyboard.press("Control+v");stop()
                exact("before");assert events()["attachments"]==0
            record("same-document-navigation-between-arm-and-paste",navigate_armed)
            def replace_target():
                reset();paste();busy()
                page.evaluate("""()=>{
                  let old=document.getElementById('prompt-textarea');old.id='retired';
                  let n=document.createElement('div');n.id='prompt-textarea';n.contentEditable='true';
                  n.textContent='replacement';old.after(n);n.focus();
                }""")
                stop();page.wait_for_timeout(250)
                assert page.locator("#prompt-textarea").text_content()=="replacement"
                assert events()["submits"]==0
            record("replacement-root-with-same-id",replace_target)
            def hidden_tab():
                reset();paste();busy()
                other=context.new_page()
                try:
                    other.bring_to_front()
                    page.wait_for_function("!document.hasFocus()||document.hidden",timeout=5000)
                    stable_partial()
                finally:
                    other.close();page.bring_to_front()
            record("tab-switch-mid-operation",hidden_tab)
            def expired():
                reset();copy(LONG);arm()
                page.wait_for_function("window.__ibpStatus.includes('Disarmed')",timeout=18000)
                page.keyboard.press("Control+v")
                assert events()["attachments"]==1;exact("")
            record("arm-expires-and-normal-paste-resumes",expired)
            def synthetic_paste():
                reset();copy(LONG);arm()
                page.evaluate("""()=>{const d=new DataTransfer();d.setData('text/plain','not trusted');
                  document.getElementById('prompt-textarea').dispatchEvent(new ClipboardEvent('paste',{clipboardData:d,bubbles:true,cancelable:true}));}""")
                # Reference editor may itself accept a synthetic paste; IBP must
                # not report a completed long delivery or consume the OS clipboard.
                assert not events()["status"].startswith("IBP: Verified ")
                assert clipboard()==LONG
                return {"syntheticModelLength":len(model()["text"])}
            record("untrusted-paste-does-not-start-ibp",synthetic_paste)
            def reject_mid_selection():
                reset("before");copy(LONG);arm()
                page.evaluate("""()=>{let n=document.querySelector('#prompt-textarea p').firstChild,r=document.createRange();
                  r.setStart(n,0);r.setEnd(n,2);let s=getSelection();s.removeAllRanges();s.addRange(r)}""")
                page.keyboard.press("Control+v");stop();exact("before")
            record("selection-change-between-arm-and-paste",reject_mid_selection)
            def duplicate_ids():
                reset("before")
                page.evaluate("""()=>{let e=document.createElement('div');e.id='prompt-textarea';e.contentEditable='true';
                e.textContent='other';document.body.prepend(e)}""")
                page.keyboard.press("Control+Alt+v")
                assert "Armed" not in events()["status"]
                exact("before")
                assert page.locator("#prompt-textarea").first.text_content()=="other"
            record("ambiguous-duplicate-composer-id",duplicate_ids)
            def enter_held():
                reset();paste();busy()
                page.keyboard.down("Enter")
                try:
                    stop()
                    page.keyboard.down("Enter") # a real repeated keydown
                    assert events()["submits"]==0,events()
                finally:page.keyboard.up("Enter")
            record("held-enter-repeat-after-cancellation",enter_held,"safety")
            def form_click():
                reset();paste();busy();page.locator("#send").click()
                stable_partial();assert events()["submits"]==0,events()
            record("form-submit-button-while-busy",form_click,"safety")
            def delayed_reconciliation():
                reset()
                # Fault-injection control: a delayed app-level change after the
                # final visible verification. This is a scope test, not a live app claim.
                page.evaluate("""()=>{window.addEventListener('input',()=>{
                 const m=pmFixture.snapshot();
                 if(document.querySelector('#prompt-textarea').textContent.length===25000)
                   setTimeout(()=>pmFixture.reset('delayed replacement'),350);
                })}""")
                paste("a"*25000);wait_done()
                assert "Verified " in events()["status"]
                page.wait_for_function("pmFixture.snapshot().text==='delayed replacement'",timeout=5000)
                assert "Verified " not in events()["status"],"stale success notification after model replacement"
            record("delayed-post-verification-reconciliation",delayed_reconciliation,"fault-injection")
            def attachment_change():
                reset()
                page.evaluate("""()=>{window.addEventListener('input',()=>{if(!fixture.attachments){
                  fixture.attachments++;document.getElementById('attachment-state').textContent='fixture attachment';
                }})}""")
                paste("a"*25000);wait_done()
                assert events()["attachments"]==1
                assert "Verified " not in events()["status"],"successful text verdict despite independent attachment state change"
            record("attachment-state-change-during-delivery",attachment_change,"fault-injection")
            def native_command_failure(mode):
                reset()
                page.evaluate("""mode=>{const native=document.execCommand.bind(document);let n=0;
                  document.execCommand=(cmd,ui,value)=>{if(++n===2){
                    if(mode==='throw')throw Error('fixture rejection');
                    if(mode==='after')native(cmd,ui,value);
                    return false;
                  }return native(cmd,ui,value)};
                }""",mode)
                paste("a"*25000);stop();m=model()["text"];page.wait_for_timeout(300)
                assert len(m)==(19998 if mode=="after" else 9999)
                assert model()["text"]==m and events()["submits"]==0
                assert "9,999 code units verified" in events()["status"],events()
            for mode in ["reject","after","throw"]:
                record("native-command-"+mode,lambda mode=mode:native_command_failure(mode))
            def composition():
                reset();paste();busy()
                session=page.context.new_cdp_session(page)
                try:
                    session.send("Input.imeSetComposition",{"text":"入力","selectionStart":2,"selectionEnd":2})
                    stop()
                    m=model()["text"];page.wait_for_timeout(250)
                    assert model()["text"]==m and len(m)<len(LONG)
                    assert events()["submits"]==0
                finally:
                    session.detach()
            if engine=="chromium":record("chromium-cdp-ime-during-insertion",composition,"protocol-ime")
            else:
                results.append({"case":"native-firefox-ime","status":"NOT-RUN","kind":"physical-ime","reason":"No native IME fixture on this runner"})
            # Exercise the projector against explicit supported and unsupported
            # DOM representations. No application private state is used.
            def projection(markup,expected,reject=False):
                got=page.evaluate("""html=>{const e=document.createElement('div');e.innerHTML=html;
                  if(typeof window.__auditProject!=='function')return {harnessError:'missing projector closure'};
                  try{return {text:window.__auditProject(e)}}catch(err){return {error:String(err)}}}""",markup)
                assert "harnessError" not in got,got
                if reject:assert "error" in got and "ReferenceError" not in got["error"],got
                else:assert got.get("text")==expected,got
            for label,markup,expected in [
                ("paragraphs","<p>a</p><p><br></p><p>b</p>","a\n\nb"),
                ("text-and-div","a<div>b</div><div><br></div>","a\nb\n"),
                ("normal-inline-span","<p>a<span>b</span></p>","ab"),
                ("ordinary-hard-break","<p>a<br>b</p>","a\nb")]:
                record("project-"+label,lambda m=markup,e=expected:projection(m,e))
            for label,markup in [
                ("image","<p>a<img alt='real image' src='image.png'></p>"),
                ("unknown-block","<section>a</section>"),
                ("noneditable-span","<p><span contenteditable='false'>a</span></p>"),
                ("hidden-span","<p>a<span hidden>b</span></p>"),
                ("aria-hidden-span","<p>a<span aria-hidden='true'>b</span></p>"),
                ("noneditable-paragraph","<p contenteditable='false'>a</p>"),
                ("hidden-paragraph","<p hidden>a</p>"),
                ("unsupported-decoration-class","<p>a<br class='ProseMirror-trailingBreak'></p>")]:
                record("project-reject-"+label,lambda m=markup:projection(m,None,True),"projection-policy")
        elif group=="differential":
            # Cartesian short multiline corpus: independent reference model
            # construction, ordinary paste and native edit command. Each case
            # resets the model, not the production runtime or clipboard code.
            reset()
            for i,(a,b,c,sep) in enumerate(itertools.product(
                    ["a","  // x","{}",""],["b","{}","  ",""],["c","alpha"],["\n","\n\n"])):
                raw=sep.join((a,b,c))
                def compare(raw=raw):
                    page.evaluate("s=>pmFixture.reset(s)",raw);exact(raw)
                    page.evaluate("pmFixture.reset('')")
                    copy(raw);page.keyboard.press("Control+v");page.wait_for_timeout(150)
                    ordinary=model()["text"]
                    page.evaluate("pmFixture.reset('')")
                    page.evaluate("""s=>{const p=document.querySelector('#prompt-textarea p'),r=document.createRange();
                      r.setStart(p,0);r.collapse(true);const sel=getSelection();sel.removeAllRanges();sel.addRange(r);
                      return document.execCommand('insertText',false,s)}""",raw)
                    page.wait_for_timeout(150)
                    native=model()["text"]
                    # Report both outcomes separately, retain exact strings
                    # because these are tiny generated synthetic fixtures.
                    return {"ordinaryExact":ordinary==raw,"nativeExact":native==raw,
                      "expected":raw,"ordinary":ordinary,"native":native}
                record(f"native-diff-{i:03d}",compare,"characterization")
        print("SUMMARY "+json.dumps({"engine":engine,"version":browser.version,"group":group,
          "counts":{k:sum(r["status"]==k for r in results) for k in ["PASS","FAIL","NOT-RUN"]},
          "differentialNativeMismatch":sum(r.get("nativeExact") is False for r in results),
          "differentialOrdinaryMismatch":sum(r.get("ordinaryExact") is False for r in results)},ensure_ascii=False),flush=True)
        browser.close()
        if any(r["status"]=="FAIL" for r in results):raise SystemExit(1)
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("engine",choices=["chromium","firefox"]);p.add_argument("group",choices=["lifecycle","differential"]);a=p.parse_args();main(a.engine,a.group)
