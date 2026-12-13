"use strict";
// Only explicit top-level STL navigations are redirected. No page content scripts.
const grants=new Map();
let automatic=true;
const settingsReady=browser.storage.local.get("automatic").then(s=>{automatic=s.automatic!==false;}).catch(()=>{});
const viewerBase=browser.runtime.getURL("viewer.html");
function badge(){
  browser.browserAction.setBadgeText({text:automatic?"ON":"OFF"}).catch(()=>{});
  browser.browserAction.setTitle({title:"Automatic STL preview "+(automatic?"enabled":"disabled")+" — click to toggle"}).catch(()=>{});
}
settingsReady.then(badge);
browser.browserAction.onClicked.addListener(async()=>{
  await settingsReady; automatic=!automatic; badge();
  await browser.storage.local.set({automatic});
});
function grant(tabId,url){
  if(!httpURL(url)||tabId<0)throw new Error("Unsupported STL URL");
  // Keep forward/back reloads working during this background session, with bounded storage.
  const owned=[...grants].filter(([,g])=>g.tabId===tabId);
  if(owned.length>=32)grants.delete(owned[0][0]);
  while(grants.size>=512)grants.delete(grants.keys().next().value);
  const token=crypto.randomUUID();
  grants.set(token,{tabId,url});
  return viewerBase+"#"+token;
}
browser.tabs.onRemoved.addListener(tabId=>{
  for(const [token,g] of grants)if(g.tabId===tabId)grants.delete(token);
});
browser.runtime.onMessage.addListener((message,sender)=>{
  if(message?.type!=="stl:claim"||sender.frameId!==0||!sender.tab||sender.url?.split("#")[0]!==viewerBase)return undefined;
  const g=grants.get(message.token);
  if(!g||g.tabId!==sender.tab.id)return Promise.resolve({error:"Preview session expired. Reopen the original link."});
  return Promise.resolve({url:g.url,filename:safeFilename(g.url)});
});
browser.webRequest.onHeadersReceived.addListener(async details=>{
  await settingsReady;
  if(!automatic||!isSTLResponse(details))return {};
  return {redirectUrl:grant(details.tabId,details.url)};
},{urls:["http://*/*","https://*/*"],types:["main_frame"]},["blocking","responseHeaders"]);
browser.runtime.onInstalled.addListener(()=>{
  browser.contextMenus.create({
    id:"stl-open-link",title:"Open link in STL viewer",contexts:["link"],
    targetUrlPatterns:["http://*/*","https://*/*"]
  });
});
browser.contextMenus.onClicked.addListener(async(info,tab)=>{
  if(info.menuItemId!=="stl-open-link"||!httpURL(info.linkUrl))return;
  const created=await browser.tabs.create({active:true,...(tab?.id!==undefined?{openerTabId:tab.id}:{})});
  try{await browser.tabs.update(created.id,{url:grant(created.id,info.linkUrl)});}
  catch(error){console.error("Unable to open STL preview",error);}
});
