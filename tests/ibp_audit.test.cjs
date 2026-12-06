"use strict";
const test=require("node:test");
const assert=require("node:assert/strict");
const core=require("../firefox/ibp/core.js");
function rng(seed){let state=seed>>>0;return n=>{state=(Math.imul(state,1664525)+1013904223)>>>0;return state%n;};}
const random=rng(0x1B5025);
const alphabet=["a","z"," ","\t","\r","\n","\r\n","😀","👩‍💻","e\u0301","\u00a0","\u200b","\u202f","\u2028","漢","ع","𐐀","\ufeff"];
function sample(n){return Array.from({length:n},()=>alphabet[random(alphabet.length)]).join("");}
function check(raw,bound){
 const chunks=core.segment(raw,bound);
 assert.equal(chunks.join(""),raw);
 assert(chunks.every(c=>c.length>0&&c.length<=bound));
 for(let i=1;i<chunks.length;i++){
  assert(!(/[\uD800-\uDBFF]$/.test(chunks[i-1])&&/^[\uDC00-\uDFFF]/.test(chunks[i])));
  assert(!(chunks[i-1].endsWith("\r")&&chunks[i].startsWith("\n")));
 }
}
test("5,000 seeded Unicode/CRLF segmentation trials",()=>{
 for(let i=0;i<5000;i++)check(sample(random(260)),2+random(127));
});
test("128 large boundary trials",()=>{
 for(let i=0;i<128;i++)check("x".repeat(9996+i%7)+alphabet[i%alphabet.length]+sample(12000+i%11),9999);
});
test("80 exact boundary variations and 512 randomized structured line plans",()=>{
 for(const n of [0,1,2,9998,9999,10000,10001,19998,19999,24999,25000,25001,29997,59994,100000,250000]){
  for(const tail of ["","😀","\r\n","\n\n","e\u0301"])check("a".repeat(n)+tail,9999);
 }
 for(let i=0;i<512;i++){
  const raw=core.normalize(sample(random(260))),bound=2+random(40);
  const chunks=core.lineSafeSegment(raw,bound);
  assert.equal(chunks.join(""),raw);
  assert(chunks.every(c=>c.length<=bound&&(c==="\n"||!c.endsWith("\n"))));
 }
});
function adapter(initial,mode,faultAt=1){
 let text=initial,valid=true,writes=0,settled=0;
 return {get writes(){return writes},get text(){return text},valid(){return valid},
  read(){if(mode==="read-throw"&&settled===faultAt)throw Error("read failed");return text},
  insert(s){
   writes++;
   if(writes===faultAt){
    if(mode==="reject")return false;
    if(mode==="throw")throw Error("insert failed");
    if(mode==="drop"){text+=s.slice(0,-1);return true}
    if(mode==="duplicate"){text+=s+s;return true}
    if(mode==="wrong-order"){text=s+text;return true}
   }
   text+=s;return true;
  },
  async settle(){
   settled++;
   if(settled!==faultAt)return;
   if(mode==="cancel")valid=false;
   if(mode==="external")text+="X";
   if(mode==="settle-throw")throw Error("settle failed");
  }
 };
}
test("54 injected first/middle/final chunk faults; no retry",async()=>{
 for(const mode of ["reject","throw","drop","duplicate","wrong-order","cancel","external","read-throw","settle-throw"])
  for(const initial of ["before: ","before\n\n"])
   for(const index of [1,2,3]){
    const a=adapter(initial,mode,index);
    const r=await core.deliver("A".repeat(9999)+"B".repeat(9999)+"C".repeat(432),a,{initial});
    assert.equal(r.ok,false,mode);assert.equal(a.writes,index,mode);
    assert.equal(r.chunksVerified,index-1,mode);assert.equal(r.verified,(index-1)*9999,mode);
   }
});
test("128 random append deliveries",async()=>{
 for(let i=0;i<128;i++){
  const initial=core.normalize(sample(random(100))),payload=sample(30+random(300)),a=adapter(initial,"pass");
  const result=await core.deliver(payload,a,{initial,bound:2+random(128),lineSafe:i%2===0});
  assert.equal(result.ok,true);assert.equal(a.text,initial+core.normalize(payload));assert.equal(result.verified,core.normalize(payload).length);
 }
});
test("four ceiling and NUL failures before any write",async()=>{
 for(const [initial,raw,lineSafe] of [["","x".repeat(250001),false],["z","x".repeat(250000),false],["","x\0y",false],["","x".repeat(12000)+"\n".repeat(257),true]]){
  const a=adapter(initial,"pass"),r=await core.deliver(raw,a,{initial,lineSafe});
  assert.equal(r.ok,false);assert.equal(a.writes,0);assert.equal(a.text,initial);
 }
});
