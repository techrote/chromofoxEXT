"""Install an actual test-scoped WebExtension; local isolated synthetic fixture only.
The manifest differs solely in its content-script match (loopback instead of production).
The core.js and content.js files are copied byte-for-byte from the shipped package.
Windows clipboard tests require pywin32. Never run on a personal clipboard.
"""
import argparse, functools, hashlib, http.server, json, pathlib, shutil, subprocess, sys, tempfile, threading, time, zipfile
from contextlib import contextmanager

ROOT=pathlib.Path(__file__).resolve().parents[1]
WINDOWS=sys.platform=="win32"
if WINDOWS:
    import ctypes
    import win32clipboard as wc
    from win32con import CF_UNICODETEXT
    MARKER=wc.RegisterClipboardFormat("Chromofox.IBP.Qualification.Marker")
    def clip_action(fn):
        for _ in range(30):
            try: wc.OpenClipboard();break
            except Exception: time.sleep(.05)
        else: raise RuntimeError("clipboard unavailable")
        try: return fn()
        finally: wc.CloseClipboard()
    def copy(s):
        def write():
            wc.EmptyClipboard()
            wc.SetClipboardText(s,CF_UNICODETEXT)
            wc.SetClipboardData(MARKER,b"IBP qualification marker\x00")
        clip_action(write)
    def clipboard():
        return clip_action(lambda:wc.GetClipboardData(CF_UNICODETEXT))
    def witness():
        return (ctypes.windll.user32.GetClipboardSequenceNumber(),clip_action(lambda:wc.GetClipboardData(MARKER)))
else:
    def copy(s):
        subprocess.run(["xclip","-selection","clipboard","-in"],input=s.encode(),stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,check=True)
    def clipboard(): return subprocess.check_output(["xclip","-selection","clipboard","-out"]).decode()
    def witness(): return None

HTML="""<!doctype html><meta charset=utf-8>
<style>#prompt-textarea{white-space:pre-wrap;min-height:100px;width:800px;overflow-wrap:anywhere;border:1px solid gray}#prompt-textarea p{margin:0}</style>
<div id="mount"></div><button id="other">Other</button>
<script>window.fixture={pastes:0,attachments:0,submits:0,inputs:0};
window.addEventListener('paste',e=>{
 fixture.pastes++;
 if(e.clipboardData.getData('text/plain').length>=10000){
  fixture.attachments++;e.preventDefault();e.stopImmediatePropagation()
 }
},true);
window.addEventListener('input',()=>fixture.inputs++,true);
</script><script src="bundle.js"></script>"""

class QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self,*args): pass
@contextmanager
def fixture(root):
    site=root/"site";site.mkdir()
    (site/"index.html").write_text(HTML,encoding="utf-8")
    shutil.copyfile(ROOT/"tests/pm-fixture/bundle.js",site/"bundle.js")
    server=http.server.ThreadingHTTPServer(("127.0.0.1",0),functools.partial(QuietHandler,directory=str(site)))
    thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
    try: yield f"http://127.0.0.1:{server.server_port}/index.html"
    finally: server.shutdown();server.server_close();thread.join()

def stage(root,engine):
    src=ROOT/("firefox" if engine=="firefox" else "chrome")/"ibp"
    package=root/"extension";package.mkdir()
    manifest=json.loads((src/"manifest.json").read_text(encoding="utf-8"))
    manifest["content_scripts"][0]["matches"]=["http://127.0.0.1/*"]
    (package/"manifest.json").write_text(json.dumps(manifest),encoding="utf-8")
    hashes={}
    for name in ["core.js","content.js"]:
        shutil.copyfile(src/name,package/name)
        assert (src/name).read_bytes()==(package/name).read_bytes()
        hashes[name]=hashlib.sha256((src/name).read_bytes()).hexdigest()
    return package,hashes

class Firefox:
    def __init__(self,root,package):
        from selenium import webdriver
        from selenium.webdriver.firefox.options import Options
        options=Options()
        options.set_preference("browser.startup.homepage","about:blank")
        options.set_preference("browser.shell.checkDefaultBrowser",False)
        self.d=webdriver.Firefox(options=options)
        self.version=self.d.capabilities.get("browserVersion")
        xpi=root/"test.xpi"
        with zipfile.ZipFile(xpi,"w",zipfile.ZIP_DEFLATED) as z:
            for path in package.iterdir(): z.write(path,path.name)
        self.addon=self.d.install_addon(str(xpi),temporary=True)
    def goto(self,url): self.d.get(url)
    def evaluate(self,expr,arg=None):
        if arg is None:return self.d.execute_script("return ("+expr+")")
        return self.d.execute_script("return ("+expr+")(arguments[0])",arg)
    def key(self,kind):
        from selenium.webdriver.common.action_chains import ActionChains
        from selenium.webdriver.common.keys import Keys
        a=ActionChains(self.d)
        if kind=="arm":a.key_down(Keys.CONTROL).key_down(Keys.ALT).send_keys("v").key_up(Keys.ALT).key_up(Keys.CONTROL)
        elif kind=="paste":a.key_down(Keys.CONTROL).send_keys("v").key_up(Keys.CONTROL)
        elif kind=="escape":a.send_keys(Keys.ESCAPE)
        else:raise ValueError(kind)
        a.perform()
    def close(self):self.d.quit()

class Chromium:
    def __init__(self,root,package):
        from playwright.sync_api import sync_playwright
        self.pw=sync_playwright().start()
        self.ctx=self.pw.chromium.launch_persistent_context(str(root/"profile"),headless=False,
            args=[f"--disable-extensions-except={package}",f"--load-extension={package}"])
        self.p=self.ctx.pages[0] if self.ctx.pages else self.ctx.new_page()
        self.version=self.ctx.browser.version if self.ctx.browser else self.p.evaluate("navigator.userAgent")
    def goto(self,url): self.p.goto(url)
    def evaluate(self,expr,arg=None):
        if arg is None:return self.p.evaluate("()=>("+expr+")")
        return self.p.evaluate(expr,arg)
    def key(self,kind):self.p.keyboard.press({"arm":"Control+Alt+v","paste":"Control+v","escape":"Escape"}[kind])
    def close(self):self.ctx.close();self.pw.stop()

def wait(fn,timeout=30):
    end=time.monotonic()+timeout
    while time.monotonic()<end:
        if fn():return
        time.sleep(.05)
    raise AssertionError("wait deadline exceeded")

def run(engine):
    with tempfile.TemporaryDirectory() as td:
        root=pathlib.Path(td)
        package,hashes=stage(root,engine)
        with fixture(root) as url:
            b=Firefox(root,package) if engine=="firefox" else Chromium(root,package)
            results=[]
            def model():return b.evaluate("window.pmFixture.snapshot()")
            def counts():return b.evaluate("window.fixture")
            def reset(initial=""):
                b.goto(url);wait(lambda:b.evaluate("!!window.pmFixture"))
                b.evaluate("s=>pmFixture.reset(s)",initial)
                assert model()["text"]==initial
                # The code is not in the page's JS global environment.
                assert b.evaluate("typeof IBPCore")== "undefined","not isolated"
            def test(name,fn):
                start=time.monotonic()
                try:fn();r={"case":name,"status":"PASS"}
                except Exception as e:
                    r={"case":name,"status":"FAIL","error":str(e)[:300]}
                    try:r.update({"modelLength":len(model()["text"]),"counts":counts(),"statusHost":b.evaluate("!!document.querySelector('[data-chromofox-ibp-status]')")})
                    except Exception:pass
                r["seconds"]=round(time.monotonic()-start,3)
                results.append(r);print(json.dumps(r),flush=True)
            def complete(raw,initial="",reuse=False):
                if not reuse:reset(initial)
                baseline=counts()
                copy(raw);original=clipboard();before=witness()
                b.key("arm")
                wait(lambda:b.evaluate("!!document.querySelector('[data-chromofox-ibp-status]')"),5)
                b.key("paste")
                expected=initial+raw.replace("\r\n","\n").replace("\r","\n")
                wait(lambda:model()["text"]==expected,45)
                # Ensure final reconciliation has completed, no extra edits.
                time.sleep(.35);m=model();f=counts()
                assert m["text"]==expected and m["roundTrip"]==expected and m["selectionAtEnd"]
                assert f["attachments"]==baseline["attachments"] and f["pastes"]==baseline["pastes"] and f["submits"]==baseline["submits"],f
                assert clipboard()==original,"clipboard text changed"
                assert witness()==before,"clipboard sequence or custom format changed"
            def ordinary(n):
                reset();copy("a"*n);b.key("paste")
                wait(lambda:counts()["pastes"]==1)
                if n<=9999:
                    wait(lambda:model()["text"]=="a"*n);assert counts()["attachments"]==0
                else: assert model()["text"]=="" and counts()["attachments"]==1
            try:
                for n in [9999,10000]:test(f"ordinary-{n}",lambda n=n:ordinary(n))
                for n in [10000,25000,59994,100000,250000]:test(f"installed-delivery-{n}",lambda n=n:complete("a"*n))
                md="\n".join(f"## Requirement {i:04d}\n    code_{i:04d} = \"αβ😀\"  " for i in range(310))+"\n"
                test("installed-620-line-markdown",lambda:complete(md))
                test("installed-unicode-boundary",lambda:complete("a"*9998+"😀"+"e\u0301👩‍💻"*2500))
                test("installed-trailing-LF",lambda:complete("x"*25000+"\n\n\n"))
                test("installed-append",lambda:complete("b"*25000,"prior\n\n"))
                def twice():
                    reset();a="first"+"x"*20000+"\n\n";b="second"+"y"*20000
                    complete(a,reuse=True);complete(b,a,reuse=True)
                test("installed-repeated-use",twice)
                def cancel():
                    reset();copy("q"*250000);before=witness()
                    b.key("arm");wait(lambda:b.evaluate("!!document.querySelector('[data-chromofox-ibp-status]')"),5);b.key("paste")
                    wait(lambda:model()["changes"]>0,5);b.key("escape")
                    time.sleep(.25);first=model()["text"];time.sleep(.4)
                    assert first==model()["text"] and len(first)<250000 and counts()["submits"]==0
                    assert clipboard()=="q"*250000 and witness()==before
                test("installed-escape-cancellation",cancel)
                print(json.dumps({"engine":engine,"version":b.version,"os":sys.platform,"scriptSha256":hashes,
                                  "windowsClipboardSequenceAndMarker":WINDOWS,"cases":results},indent=2),flush=True)
            finally:b.close()
            if any(r["status"]=="FAIL" for r in results):raise SystemExit(1)

if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("engine",choices=["firefox","chromium"]);run(p.parse_args().engine)
