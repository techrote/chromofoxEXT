"""Installed-extension recovery and clipboard audit. Synthetic local fixtures only.
No testing on an owner's clipboard. Uses the byte-identical production scripts.
"""
import argparse,json,pathlib,random,struct,tempfile,time,sys,hashlib
from ibp_installed import Firefox,Chromium,stage,fixture,wait,copy,clipboard,witness,WINDOWS

NATIVE="""<!doctype html><meta charset=utf-8>
<style>#prompt-textarea{white-space:pre-wrap;width:800px;height:150px;border:1px solid gray}</style>
<div id="mount"></div><button id="other">Other</button>
<script>
window.fixture={pastes:0,attachments:0,submits:0,inputs:0,types:[],files:0,beforeinputs:0};
window.addEventListener('paste',e=>{
 fixture.pastes++;fixture.types=Array.from(e.clipboardData.types);fixture.files=e.clipboardData.files.length;
 if(e.clipboardData.getData('text/plain').length>=10000){fixture.attachments++;e.preventDefault()}
},true);
window.addEventListener('beforeinput',e=>{fixture.beforeinputs++;if(window.rejectBeforeInput)e.preventDefault()},true);
window.addEventListener('input',()=>fixture.inputs++,true);
window.addEventListener('keydown',e=>{if(e.key==='Enter')fixture.submits++});
window.setup=(options)=>{
 const e=document.createElement(options.tag==='textarea'?'textarea':'div');e.id='prompt-textarea';
 if(options.tag!=='textarea'){e.contentEditable=options.tag==='plaintext'?'plaintext-only':'true';e.textContent=options.initial||''}
 else {e.value=options.initial||'';if(options.max)e.maxLength=options.max;e.readOnly=!!options.readonly;}
 document.getElementById('mount').replaceChildren(e);e.focus();
 if(e.tagName==='TEXTAREA')e.setSelectionRange(e.value.length,e.value.length);
 else {const r=document.createRange();r.selectNodeContents(e);r.collapse(false);const s=getSelection();s.removeAllRanges();s.addRange(r);}
 window.rejectBeforeInput=!!options.reject;
};
window.value=()=>{const e=document.getElementById('prompt-textarea');return e.tagName==='TEXTAREA'?e.value:e.textContent};
</script>"""
def sha(s):return hashlib.sha256(s.encode()).hexdigest()
def units(s):return len(s.encode("utf-16-le"))//2
def native_key(b,engine,key,shift=False):
    if engine=="firefox":
        from selenium.webdriver.common.action_chains import ActionChains
        from selenium.webdriver.common.keys import Keys
        a=ActionChains(b.d).key_down(Keys.CONTROL)
        if shift:a.key_down(Keys.SHIFT)
        a.send_keys(key)
        if shift:a.key_up(Keys.SHIFT)
        a.key_up(Keys.CONTROL).perform()
    else:b.p.keyboard.press("Control+"+("Shift+" if shift else "")+key)

def run(engine):
    rows=[]
    with tempfile.TemporaryDirectory() as td:
        root=pathlib.Path(td);package,hashes=stage(root,engine)
        with fixture(root) as url:
            (root/"site"/"native.html").write_text(NATIVE,encoding="utf-8")
            b=Firefox(root,package) if engine=="firefox" else Chromium(root,package)
            def pm(initial=""):
                b.goto(url);wait(lambda:b.evaluate("!!window.pmFixture"))
                b.evaluate("s=>pmFixture.reset(s)",initial)
                assert b.evaluate("pmFixture.snapshot().text")==initial
            def native(tag="textarea",initial="",**options):
                b.goto(url.replace("index.html","native.html"))
                b.evaluate("o=>setup(o)",{"tag":tag,"initial":initial,**options})
                assert b.evaluate("value()")==initial
            def cnt():return b.evaluate("window.fixture")
            def model():return b.evaluate("pmFixture.snapshot().text")
            def val():return b.evaluate("value()")
            def arm_paste(raw=None):
                if raw is not None:copy(raw)
                b.key("arm");wait(lambda:b.evaluate("!!document.querySelector('[data-chromofox-ibp-status]')"),5)
                b.key("paste")
            def test(name,fn,kind="gate"):
                start=time.monotonic()
                try:
                    detail=fn() or {}
                    row={"case":name,"kind":kind,"status":"PASS",**detail}
                except Exception as exc:row={"case":name,"kind":kind,"status":"FAIL","error":str(exc)[:350]}
                row["seconds"]=round(time.monotonic()-start,3);rows.append(row);print(json.dumps(row),flush=True)
            def seeded():
                rng=random.Random(0x1B5025)
                atoms=["alpha ","  ","\t","αβ","😀","e\u0301","漢字","  // x\n","abc\n\n","{}\n","- [ ] test\n"]
                for i in range(6):
                    raw="x"*(9979+i)+''.join(rng.choice(atoms) for _ in range(650+17*i))+("\n"*(i%4))
                return raw
            def installed_payload(raw):
                pm();arm_paste(raw)
                time.sleep(2)
                actual=model()
                assert actual==raw,{"expectedUnits":units(raw),"actualUnits":units(actual),"expectedSha":sha(raw),"actualSha":sha(actual)}
                assert cnt()["attachments"]==0 and cnt()["submits"]==0
            def ordinary_cumulative():
                pm();expected=""
                for i in range(6):
                    chunk=chr(65+i)*9999;copy(chunk);b.key("paste");expected+=chunk
                    wait(lambda:model()==expected,10)
                assert cnt()["pastes"]==6 and cnt()["attachments"]==0 and cnt()["submits"]==0
                return {"units":len(expected)}
            def editor_type(tag):
                native(tag,"prior:")
                raw="x"*25000;arm_paste(raw)
                wait(lambda:val()=="prior:"+raw,10)
                assert cnt()["attachments"]==0 and cnt()["submits"]==0
            def undo_redo(tag):
                native(tag,"prior:")
                raw="x"*25000;arm_paste(raw);wait(lambda:val()=="prior:"+raw,10);time.sleep(.3)
                n=0
                for i in range(12):
                    native_key(b,engine,"z");time.sleep(.12);n+=1
                    if val()=="prior:":break
                assert val()=="prior:",{"undoCount":n,"length":len(val()),"hash":sha(val())}
                redo=0
                for i in range(12):
                    native_key(b,engine,"y");time.sleep(.12);redo+=1
                    if val()=="prior:"+raw:break
                if val()!="prior:"+raw:
                    # Some engines/platforms use Ctrl+Shift+Z instead.
                    for i in range(12):
                        native_key(b,engine,"z",True);time.sleep(.12);redo+=1
                        if val()=="prior:"+raw:break
                assert val()=="prior:"+raw,{"redoCount":redo,"length":len(val()),"hash":sha(val())}
                return {"undoCount":n,"redoCount":redo}
            def undo_after_cancel():
                native("textarea","prior:");raw="x"*249994;arm_paste(raw)
                wait(lambda:len(val())>6,5);b.key("escape");time.sleep(.4)
                partial=val()
                assert 6<len(partial)<250000
                for n in range(12):
                    native_key(b,engine,"z");time.sleep(.12)
                    if val()=="prior:":break
                assert val()=="prior:",{"length":len(val()),"hash":sha(val())}
                return {"partialUnits":len(partial)-6,"undoCount":n+1}
            def maximum():
                native("textarea",max=12000);arm_paste("x"*25000);time.sleep(1.2)
                assert len(val())<=12000,{"actual":len(val()),"limit":12000}
                assert cnt()["submits"]==0
                return {"acceptedUnits":len(val())}
            def readonly():
                native("textarea","prior:",readonly=True);arm_paste("x"*25000);time.sleep(.7)
                assert val()=="prior:" and cnt()["submits"]==0
            def beforeinput_policy():
                native("textarea",reject=True);arm_paste("x"*25000);time.sleep(1.2)
                assert val()=="",{"actualUnits":len(val()),"beforeinputEvents":cnt()["beforeinputs"],
                                  "inputEvents":cnt()["inputs"]}
            test("installed-seeded-mixed-05",lambda:installed_payload(seeded()))
            test("installed-minimized-interior-LF",lambda:installed_payload("x"*9984+"  // x\n{}\nalpha"+"y"*12000))
            test("ordinary-local-six-bounded-pastes",ordinary_cumulative,"local-control")
            for tag in ["textarea","contenteditable","plaintext"]:
                test("installed-editor-"+tag,lambda tag=tag:editor_type(tag))
                test("native-undo-redo-"+tag,lambda tag=tag:undo_redo(tag),"recovery")
            test("native-undo-after-cancel",undo_after_cancel,"recovery")
            test("native-textarea-maxlength",maximum)
            test("native-textarea-readonly",readonly)
            test("native-beforeinput-cancel-policy",beforeinput_policy,"policy-fixture")
            if WINDOWS:
                from ibp_installed import wc,clip_action,CF_UNICODETEXT,MARKER
                htmlformat=wc.RegisterClipboardFormat("HTML Format")
                rtfformat=wc.RegisterClipboardFormat("Rich Text Format")
                def rich_clipboard(raw):
                    fragment=b"<b>synthetic rich alternative</b>"
                    html=b"<html><body><!--StartFragment-->"+fragment+b"<!--EndFragment--></body></html>"
                    template="Version:0.9\r\nStartHTML:{:010d}\r\nEndHTML:{:010d}\r\nStartFragment:{:010d}\r\nEndFragment:{:010d}\r\n"
                    start=len(template.format(0,0,0,0).encode("ascii"))
                    sf=start+html.index(b"<!--StartFragment-->")+len(b"<!--StartFragment-->")
                    ef=start+html.index(b"<!--EndFragment-->")
                    payload=template.format(start,start+len(html),sf,ef).encode("ascii")+html+b"\0"
                    rtf=b"{\\rtf1\\ansi synthetic rich alternative}\0"
                    def write():
                        wc.EmptyClipboard();wc.SetClipboardText(raw,CF_UNICODETEXT)
                        wc.SetClipboardData(htmlformat,payload);wc.SetClipboardData(rtfformat,rtf)
                        wc.SetClipboardData(MARKER,b"IBP rich fixture\0")
                    clip_action(write)
                def rich():
                    pm();raw="plain text "*1200;rich_clipboard(raw)
                    before=witness();formats=clip_action(lambda:(wc.GetClipboardData(htmlformat),wc.GetClipboardData(rtfformat)))
                    arm_paste();wait(lambda:model()==raw,10);time.sleep(.3)
                    assert clipboard()==raw and witness()==before
                    assert clip_action(lambda:(wc.GetClipboardData(htmlformat),wc.GetClipboardData(rtfformat)))==formats
                    assert cnt()["pastes"]==0 and cnt()["attachments"]==0
                test("windows-multiformat-text-html-rtf-preserved",rich,"clipboard")
                def image_only():
                    from win32con import CF_DIB
                    native("textarea")
                    # One synthetic 24-bit pixel, no private clipboard data.
                    dib=struct.pack("<IiiHHIIiiII",40,1,1,1,24,0,4,0,0,0,0)+b"\x00\xff\x00\x00"
                    def write():
                        wc.EmptyClipboard();wc.SetClipboardData(CF_DIB,dib)
                        wc.SetClipboardData(MARKER,b"IBP image fixture\0")
                    clip_action(write);before=witness()
                    arm_paste();time.sleep(.5);c=cnt()
                    assert c["pastes"]==1 and c["attachments"]==0 and val()==""
                    assert witness()==before
                    return {"fileCount":c["files"],"clipboardTypes":c["types"],
                            "fileBranchQualified":c["files"]>0}
                test("windows-image-only-paste-not-intercepted",image_only,"clipboard")
            else:
                rows.append({"case":"windows-rich-clipboard","status":"NOT-RUN","reason":"Windows only"})
            print("SUMMARY "+json.dumps({"engine":engine,"version":b.version,"os":sys.platform,
              "counts":{k:sum(r["status"]==k for r in rows) for k in ["PASS","FAIL","NOT-RUN"]}}),flush=True)
            b.close()
            if any(r["status"]=="FAIL" for r in rows):raise SystemExit(1)
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("engine",choices=["firefox","chromium"]);run(p.parse_args().engine)
