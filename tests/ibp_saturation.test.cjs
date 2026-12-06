"use strict";
// Test only: enumerate small segmentation states and challenge the verifier with mutants.
const assert=require("node:assert/strict");
const test=require("node:test");
const fs=require("node:fs");
const vm=require("node:vm");
const core=require("../firefox/ibp/core.js");
const alphabet=["a"," ","\r","\n","😀","e\u0301"];
function* words(prefix="",depth=0){
 yield prefix;
 if(depth<5)for(const atom of alphabet)yield* words(prefix+atom,depth+1);
}
test("exhaustive alphabet up to five atoms x seven bounds",()=>{
 let count=0;
 for(const raw of words())for(let bound=2;bound<=8;bound++){
  const chunks=core.segment(raw,bound);
  assert.equal(chunks.join(""),raw);
  assert(chunks.every(c=>c.length>0&&c.length<=bound));
  for(let i=1;i<chunks.length;i++){
   assert(!(chunks[i-1].endsWith("\r")&&chunks[i].startsWith("\n")));
   assert(!(/[\uD800-\uDBFF]$/.test(chunks[i-1])&&/^[\uDC00-\uDFFF]/.test(chunks[i])));
  }
  const normal=core.normalize(raw),line=core.lineSafeSegment(normal,bound);
  assert.equal(line.join(""),normal);
  assert(line.every(c=>c.length<=bound&&(c==="\n"||!c.endsWith("\n"))));
  count++;
 }
 assert.equal(count,65317);
 console.log("EXHAUSTIVE_PLANS="+count);
});
function make(initial,mode,index){
 let value=initial,writes=0,active=true;
 return {valid:()=>active,read:()=>value,get writes(){return writes},get text(){return value},
 insert(s){writes++;if(writes===index){
   if(mode==="reject")return false;
   if(mode==="drop"){value+=s.slice(1);return true}
   if(mode==="duplicate"){value+=s+s;return true}
   if(mode==="false-after-write"){value+=s;return false}
 }value+=s;return true;},
 async settle(){if(writes===index){if(mode==="external")value+="!";if(mode==="cancel")active=false;}}
 };
}
const source=fs.readFileSync("firefox/ibp/core.js","utf8");
function mutant(from,to){
 assert(source.includes(from));
 const context={module:{exports:{}}};
 vm.runInNewContext(source.replace(from,to),context,{timeout:1000});
 return context.module.exports;
}
test("test oracle detects eight deliberately weakened local verifier variants",async()=>{
 const variants=[
 ["skip post-write equality",'if (adapter.read() !== next) return result(false, "text-mismatch");',"", "drop",3],
 ["skip validity after settling",'if (!adapter.valid()) return result(false, "cancelled-or-focus-lost");',"", "cancel",3],
 ["ignore rejected insertion",'if (!adapter.insert(chunk)) return result(false, "insertion-not-confirmed");',"adapter.insert(chunk);", "false-after-write",3],
 ["reverse planned chunks","segment(text, bound); }","segment(text, bound).reverse(); }","order",1],
 ["remove cumulative ceiling","initial.length + text.length > MAX_DRAFT","false","ceiling",1],
 ["ignore NUL check",'text.includes("\\0")',"false","nul",1],
 ["accept duplicate last chunk",'if (adapter.read() !== next) return result(false, "text-mismatch");',"if (adapter.read() !== next && count<2) return result(false, 'text-mismatch');","duplicate",3],
 ["ignore terminal external edit",'if (adapter.read() !== next) return result(false, "text-mismatch");',"if (adapter.read() !== next && count<2) return result(false, 'text-mismatch');","external",3]
 ];
 let killed=0;
 for(const [name,from,to,mode,index] of variants){
  const m=mutant(from,to);
  const initial=mode==="ceiling"?"a".repeat(250000):mode==="initial"?"before":"";
  const actual=mode==="initial"?"different":initial;
  const raw=mode==="nul"?"x\0y":mode==="ceiling"?"z":"ABCDEFGHI";
  const a=make(actual,mode,index),b=make(actual,mode,index);
  const normal=await core.deliver(raw,a,{initial,bound:3});
  const changed=await m.deliver(raw,b,{initial,bound:3});
  if(mode==="order")assert.equal(normal.ok,true,name);else assert.equal(normal.ok,false,name);
  // A mutant is killed either by a falsely successful result or by any
  // additional write/retry after the reference correctly refused to write.
  assert(mode==="order" ? (b.text!==initial+raw) : (changed.ok||b.writes!==a.writes),name);
  killed++;
 }
 console.log("MUTANTS_KILLED="+killed+"/"+variants.length);
 assert.equal(killed,8);
});
test("enumerate 288 insertion fault states across initial drafts and chunk positions",async()=>{
 let count=0;
 for(const initial of ["","before","before\n","\n\n"])
  for(const mode of ["reject","drop","duplicate","false-after-write","external","cancel"])
   for(const n of [2,3,4,5])
    for(const index of [1,n-1,n]){
     const a=make(initial,mode,index);
     const r=await core.deliver("abc".repeat(n),a,{initial,bound:3});
     assert.equal(r.ok,false);
     assert.equal(a.writes,index);
     assert.equal(r.chunksVerified,index-1);
     assert.equal(r.verified,(index-1)*3);
     count++;
    }
 assert.equal(count,288);
 console.log("FAULT_STATES="+count);
});
