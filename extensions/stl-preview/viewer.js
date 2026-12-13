"use strict";
const $=id=>document.getElementById(id);
const MAX_BYTES=64*1024*1024;
let source,filename="model.stl",original,worker,renderer,cancelled=false;
const abort=new AbortController();
function message(text){$("message").textContent=text;$("message").hidden=!text;}
function finish(){clearTimeout(timeout);$("cancel").disabled=true;}
function cancel(reason){
  cancelled=true;abort.abort();if(worker){worker.terminate();worker=null;}
  message(reason);finish();
}
const timeout=setTimeout(()=>cancel("Preview timed out. Download the original or reopen the link."),90000);
$("cancel").addEventListener("click",()=>cancel("Preview cancelled."));
$("fit").addEventListener("click",()=>renderer?.fit());
$("reset").addEventListener("click",()=>renderer?.reset());
$("download").addEventListener("click",async()=>{
  if(!source)return;
  try{
    if(original){
      const url=URL.createObjectURL(original);
      const a=document.createElement("a");a.href=url;a.download=filename;document.body.appendChild(a);a.click();a.remove();
      setTimeout(()=>URL.revokeObjectURL(url),60000);
    }else await browser.downloads.download({url:source,filename,saveAs:true});
  }catch(error){message("Download failed: "+error.message);}
});
window.addEventListener("pagehide",()=>{abort.abort();worker?.terminate();});
async function fetchBounded(url){
  // Do not forward cookies, HTTP authentication or a referrer to a privileged cross-origin fetch.
  const response=await fetch(url,{signal:abort.signal,credentials:"omit",referrerPolicy:"no-referrer"});
  if(!response.ok)throw new Error("HTTP "+response.status+". The file may require authentication.");
  const length=Number(response.headers.get("content-length"));
  if(length>MAX_BYTES){await response.body?.cancel();throw new Error("File exceeds the 64 MiB preview limit.");}
  if(!response.body)throw new Error("Empty response.");
  const reader=response.body.getReader(),chunks=[];let total=0;
  try{
    while(true){
      const {done,value}=await reader.read();if(done)break;
      total+=value.byteLength;if(total>MAX_BYTES)throw new Error("File exceeds the 64 MiB preview limit.");
      chunks.push(value);
      message("Receiving STL… "+(total/1048576).toFixed(1)+" MiB");
    }
  }finally{await reader.cancel().catch(()=>{});reader.releaseLock();}
  return new Blob(chunks,{type:"application/octet-stream"});
}
function fmt(n){return Number(n.toPrecision(6)).toString();}
async function run(){
  const token=location.hash.slice(1);
  if(!/^[0-9a-f-]{36}$/i.test(token))throw new Error("No authorized STL preview session. Open a direct STL link or use the context menu.");
  const grant=await browser.runtime.sendMessage({type:"stl:claim",token});
  if(!grant?.url)throw new Error(grant?.error||"Preview session unavailable.");
  source=grant.url;filename=grant.filename;
  $("filename").textContent=filename;$("origin").textContent=new URL(source).origin;document.title=filename+" — STL Preview";
  $("download").disabled=false;
  if(cancelled)return;
  original=await fetchBounded(source);
  if(cancelled)return;
  message("Parsing STL…");
  const bytes=await original.arrayBuffer();if(cancelled)return;
  worker=new Worker("parser-worker.js");
  worker.onerror=event=>{if(cancelled)return;message("Parser failed: "+event.message);worker?.terminate();worker=null;finish();};
  worker.onmessage=({data})=>{
    worker?.terminate();worker=null;if(cancelled)return;
    if(data.error){message(data.error);finish();return;}
    try{
      const m=data.model;
      $("stats").textContent=m.format+" · "+m.triangles.toLocaleString()+" triangles · "+m.dimensions.map(fmt).join(" × ")+" (STL units unspecified)"+(m.degenerate?" · "+m.degenerate+" degenerate":"");
      renderer=createRenderer($("viewport"),m.vertices,message);
      $("fit").disabled=$("reset").disabled=false;message("");
    }catch(error){message(error.message);}finally{finish();}
  };
  worker.postMessage(bytes,[bytes]);
}
run().catch(error=>{if(!cancelled){message(error.message);finish();}});
