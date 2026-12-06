const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const core = require("../firefox/ibp/core.js");
test("Chrome and Firefox copies are identical", () => {
  for (const name of ["core.js","content.js","manifest.json"]) assert.equal(fs.readFileSync("firefox/ibp/"+name,"utf8"),fs.readFileSync("chrome/ibp/"+name,"utf8"));
});
for (const n of [0,1,2,9998,9999,10000,19998,24999,25000,29997,59994,100000,250000]) test("segment "+n, () => {
  const text = "a".repeat(n); const chunks=core.segment(text);
  assert.equal(chunks.join(""),text);
  assert(chunks.every(c=>c.length<=9999));
});
test("preserve surrogate and CRLF boundaries", () => {
  for (const text of ["a".repeat(9998)+"😀b","a".repeat(9998)+"\r\nb","👩‍💻\t  \n\u0301".repeat(6000)]) {
    const chunks=core.segment(text); assert.equal(chunks.join(""),text); assert(chunks.every(c=>c.length<=9999 && !/[\uD800-\uDBFF]$/.test(c)));
    for(let i=0;i<chunks.length-1;i++) assert(!(chunks[i].endsWith("\r")&&chunks[i+1].startsWith("\n")));
  }
});
test("normalization and invalid inputs",()=> {
  assert.equal(core.normalize("a\r\nb\rc\n"),"a\nb\nc\n");
  assert.throws(()=>core.segment("x",10000));
  assert.throws(()=>core.segment("x",1));
});
function mock(scenario) {
 let value=scenario==="nonempty"?"existing":"", valid=true,calls=0;
 const adapter={valid:()=>valid,read:()=>value,insert(s){calls++;if(scenario==="throw")throw Error();if(scenario==="reject")return false;value+=scenario==="corrupt"?s.slice(1):s;return true;},async settle(){if(scenario==="cancel")valid=false;if(scenario==="concurrent")value+="external";}};
 return {adapter,get value(){return value},get calls(){return calls}};
}
for (const scenario of ["pass","nonempty","corrupt","cancel","reject","throw","concurrent"]) test("delivery "+scenario,async()=>{
 const m=mock(scenario), input="x".repeat(25000);
 const r=await core.deliver(input,m.adapter);
 assert.equal(r.ok,scenario==="pass");
 assert.equal(r.verified,scenario==="pass"?25000:0);
 if(scenario==="pass"){assert.equal(m.value,input);assert.equal(m.calls,3);}
 if(scenario==="nonempty")assert.equal(m.calls,0);
});
test("partial verified prefix remains honest",async()=>{
 let value="", n=0;
 const r=await core.deliver("x".repeat(25000),{valid:()=>true,read:()=>value,insert(s){value+=++n===2?s.slice(1):s;return true},settle:async()=>{}});
 assert.equal(r.ok,false);assert.equal(r.verified,9999);assert.equal(r.chunksVerified,1);
});
test("reject NUL and local size ceiling without writes",async()=>{
 for(const input of ["x\0y","x".repeat(250001)]) { const m=mock("pass");const r=await core.deliver(input,m.adapter);assert.equal(r.ok,false);assert.equal(m.calls,0);}
});

test("append to existing draft verifies the payload, not original text",async()=>{
 let value="initial\n", n=0;
 const r=await core.deliver("x".repeat(25000),{valid:()=>true,read:()=>value,insert(s){value+=s;n++;return true},settle:async()=>{}},{initial:value});
 assert.equal(r.ok,true);assert.equal(r.verified,25000);assert.equal(n,3);
 assert.equal(value,"initial\n"+"x".repeat(25000));
});
test("aggregate ceiling includes original draft",async()=>{
 const m=mock("pass");const r=await core.deliver("x".repeat(250000),m.adapter,{initial:"a"});
 assert.equal(r.ok,false);assert.equal(m.calls,0);
});
test("stale initial draft never mutates",async()=>{
 const m=mock("nonempty");const r=await core.deliver("x".repeat(25000),m.adapter,{initial:"different"});
 assert.equal(r.ok,false);assert.equal(m.calls,0);assert.equal(r.verified,0);
});

test("terminal padding recognition requires the exact native end caret",()=>{
 const cls={contains:()=>false};
 const root={nodeType:1,tagName:"DIV",childNodes:[],contains(n){return n===this||n===p}};
 const p={nodeType:1,tagName:"P",parentNode:root,childNodes:[],nextSibling:null};
 const text={nodeType:3,nodeValue:"hello",parentNode:p};
 const first={nodeType:1,tagName:"BR",classList:cls,parentNode:p,previousSibling:text};
 const pad={nodeType:1,tagName:"BR",classList:cls,parentNode:p,previousSibling:first};
 root.childNodes=[p];p.childNodes=[text,first,pad];
 assert.equal(core.terminalPadding(root,p,2),pad);
 assert.equal(core.terminalPadding(root,p,1),null);
 assert.equal(core.terminalPadding(root,p,3),null);
 assert.equal(core.project(root),"hello\n\n");
 assert.equal(core.project(root,pad),"hello\n");
 p.nextSibling={nodeType:1};
 assert.equal(core.terminalPadding(root,p,2),null);
});

test("Gecko structured line plan isolates bounded terminal LF runs losslessly",()=>{
 const raw="x".repeat(9998)+"\n"+"y".repeat(9998)+"\n"+"z".repeat(10000)+"\n\n\n";
 const chunks=core.lineSafeSegment(raw);
 assert.equal(chunks.join(""),raw);
 assert(chunks.every(c=>c.length<=9999 && (c==="\n" || !c.endsWith("\n"))));
 assert.equal(chunks.filter(c=>c==="\n").length,5);
 assert.throws(()=>core.lineSafeSegment("\n".repeat(257)),/too-many-isolated-line-breaks/);
});
test("reject overlong isolated-line plan before any editor mutation",async()=>{
 let called=0;
 const r=await core.deliver("\n".repeat(257),{valid:()=>true,read:()=>"",insert(){called++;return true},settle:async()=>{}},{lineSafe:true});
 assert.equal(r.ok,false);assert.equal(r.verified,0);assert.equal(called,0);
});

test("only exact empty ProseMirror separator decorations are excluded",()=>{
 const attrs={alt:""};
 const node={nodeType:1,tagName:"IMG",className:"ProseMirror-separator",
  childNodes:[],nextSibling:{tagName:"BR"},getAttribute:k=>attrs[k]??null,
  hasAttribute:k=>Object.hasOwn(attrs,k)};
 const root={classList:{contains:k=>k==="ProseMirror"}};
 assert.equal(core.editorSeparator(root,node),true);
 attrs.src="image.png";assert.equal(core.editorSeparator(root,node),false);
 delete attrs.src;node.className="ProseMirror-separator other";
 assert.equal(core.editorSeparator(root,node),false);
 node.className="ProseMirror-separator";node.nextSibling=null;
 assert.equal(core.editorSeparator(root,node),false);
});
