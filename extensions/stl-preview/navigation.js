"use strict";
function httpURL(value) {
  try { const u=new URL(value); return (u.protocol==="https:"||u.protocol==="http:")&&!u.username&&!u.password?u:null; } catch { return null; }
}
function stlPath(value) {
  const u=httpURL(value);if(!u)return false;
  try{return /\.stl$/i.test(decodeURIComponent(u.pathname));}catch{return /\.stl$/i.test(u.pathname);}
}
function isSTLResponse(details) {
  if(details.type!=="main_frame"||details.method!=="GET"||details.tabId<0||details.statusCode!==200||!httpURL(details.url))return false;
  const header=(name)=>(details.responseHeaders||[]).find(h=>h.name.toLowerCase()===name)?.value||"";
  if(/^\s*attachment(?:\s*;|\s*$)/i.test(header("content-disposition")))return false;
  const mime=header("content-type").split(";")[0].trim().toLowerCase();
  if(["model/stl","model/x-stl","model/x.stl","application/sla","application/x-stl"].includes(mime))return true;
  return stlPath(details.url)&&["","application/octet-stream","binary/octet-stream","text/plain"].includes(mime);
}
function safeFilename(value) {
  const u=httpURL(value);let name="model.stl";
  if(u){try{name=decodeURIComponent(u.pathname.split("/").pop()||"model.stl");}catch{}}
  name=name.replace(/[<>:"/\\|?*\u0000-\u001f\u007f]/g,"_").replace(/^[. ]+|[. ]+$/g,"").slice(0,180)||"model";
  if(!/\.stl$/i.test(name))name+=".stl";
  return name;
}
if (typeof module !== "undefined") module.exports={httpURL,stlPath,isSTLResponse,safeFilename};
