"""Offline fault minimization for the seeded-mixed-05 Gecko interior LF loss.
All inputs are synthetic; compares native edits and clipboard paste independently
of IBP. Known failures are retained. No production runtime changes.
"""
import hashlib,json,pathlib,random,tempfile,time
from playwright.sync_api import sync_playwright
from ibp_browser import INIT,copy,clipboard
from ibp_pm import BUNDLE,HTML
def sha(s):return hashlib.sha256(s.encode()).hexdigest()
def u(s):return len(s.encode("utf-16-le"))//2
def delta(expected,observed):
    i=0
    while i<min(len(expected),len(observed)) and expected[i]==observed[i]:i+=1
    return {"expectedUnits":u(expected),"observedUnits":u(observed),"expectedSha":sha(expected),"observedSha":sha(observed),
            "firstDifference":i,"expectedWindow":repr(expected[max(0,i-10):i+15]),"observedWindow":repr(observed[max(0,i-10):i+15])}
rng=random.Random(0x1B5025)
atoms=["alpha ","  ","\t","αβ","😀","e\u0301","漢字","  // x\n","abc\n\n","{}\n","- [ ] test\n"]
for i in range(6):
    full="x"*(9979+i)+''.join(rng.choice(atoms) for _ in range(650+17*i))+("\n"*(i%4))
first=full.encode("utf-16-le")[:19998].decode("utf-16-le")
assert first=="x"*9984+"  // x\n{}\nalpha"
assert sha(first[:9990]+first[9991:])=="34cbda7588393854fea4534bd55507d594fc87cfbbcf2078b9aafc15cea8b366"
def run():
    rows=[]
    with tempfile.TemporaryDirectory() as temp,sync_playwright() as pw:
        site=pathlib.Path(temp)/"fixture.html"
        site.write_text(HTML,encoding="utf-8")
        browser=pw.firefox.launch(headless=False)
        page=browser.new_page();page.add_init_script(INIT)
        page.route("http://**/*",lambda r:r.abort())
        page.route("https://**/*",lambda r:r.abort())
        def reset():
            page.goto(site.as_uri());page.add_script_tag(path=str(BUNDLE))
            page.evaluate("pmFixture.reset('')")
        def model():return page.evaluate("pmFixture.snapshot().text")
        def native(text,command="insertText"):
            # Match the runtime's logical end preparation on the local editor.
            page.evaluate("""([cmd,text])=>{
                const e=document.querySelector('#prompt-textarea'),s=getSelection();
                const p=e.lastChild,r=document.createRange();
                if(p?.lastChild?.tagName==='BR'&&p.lastChild.classList.contains('ProseMirror-trailingBreak'))
                  r.setStartBefore(p.lastChild);
                else r.setStart(p,p.childNodes.length);
                r.collapse(true);s.removeAllRanges();s.addRange(r);
                return document.execCommand(cmd,false,cmd==='insertText'?text:null);
            }""",[command,text])
            page.wait_for_timeout(160)
        def probe(name,expected,action):
            reset();start=time.monotonic()
            try:
                action()
                actual=model()
                row={"case":name,"status":"PASS" if actual==expected else "FAIL","seconds":round(time.monotonic()-start,3),**delta(expected,actual)}
                row["structure"]=page.evaluate("""()=>{
                  const e=document.querySelector('#prompt-textarea');
                  return {blocks:e.childNodes.length,br:e.querySelectorAll('br').length,tail:e.innerHTML.slice(-100)};
                }""")
            except Exception as exc:row={"case":name,"status":"ERROR","error":str(exc)[:250]}
            rows.append(row);print(json.dumps(row),flush=True)
        def ibp():
            copy(full);page.keyboard.press("Control+Alt+v")
            page.wait_for_function("window.__ibpStatus.includes('Armed')",timeout=5000)
            page.keyboard.press("Control+v")
            page.wait_for_function("window.__ibpStatus.includes('Verified ')||window.__ibpStatus.includes('Stopped:')",timeout=20000)
        for i in range(3):probe(f"ibp-full-repeat-{i}",full,ibp)
        def ordinary():
            copy(first);page.keyboard.press("Control+v");page.wait_for_timeout(300)
        probe("ordinary-native-paste-9999",first,ordinary)
        probe("model-construction-control",first,lambda:page.evaluate("s=>pmFixture.reset(s)",first))
        for n in [0,1,16,100,1000,4096,8192,9970,9980,9983,9984,9985]:
            raw="x"*n+"  // x\n{}\nalpha"
            probe(f"direct-native-prefix-{n}",raw,lambda raw=raw:native(raw))
        for j,suffix in enumerate(["// x\n{}\nalpha","  // x\n{}\nalpha ","  // x\nX\nalpha",
                                  "  // x\n{}\nalpha\n","  // x\n{}\nalpha beta","  // x\n{}\nα",
                                  "  // x\n\n{}\nalpha","  // x\n{}\nalpha\t","abc\n{}\nalpha"]):
            raw="x"*9984+suffix
            probe(f"direct-native-suffix-{j}",raw,lambda raw=raw:native(raw))
        def split():
            # Independent strategy trial, not the shipped adapter.
            for i,line in enumerate(first.split("\n")):
                if i:native("","insertParagraph")
                if line:native(line)
        probe("native-per-line-paragraph-control",first,split)
        def split_bound():
            native(first[:8192]);native(first[8192:])
        probe("native-two-chunk-8192-control",first,split_bound)
        print(json.dumps({"engine":"firefox","version":browser.version,"cases":rows},indent=2),flush=True)
        browser.close()
        # This diagnostic is deliberately red if any loss is reproduced.
        if any(r["status"]!="PASS" for r in rows):raise SystemExit(1)
if __name__=="__main__":run()
