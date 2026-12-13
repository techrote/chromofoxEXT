"use strict";
const test=require("node:test"),assert=require("node:assert/strict");
const {parseSTL}=require("../parser.js");
const {httpURL,stlPath,isSTLResponse,safeFilename}=require("../navigation.js");
const ascii="solid example\n facet normal 0 0 1\n outer loop\n vertex 0 0 0\n vertex 2 0 0\n vertex 0 3 0\n endloop\n endfacet\nendsolid example\n";
const encode=s=>new TextEncoder().encode(s).buffer;
function binary(){
 const b=new ArrayBuffer(134),v=new DataView(b);
 new Uint8Array(b).set(new TextEncoder().encode("solid binary header"));
 v.setUint32(80,1,true);
 [0,0,0,2,0,0,0,3,0].forEach((x,i)=>v.setFloat32(96+i*4,x,true));return b;
}
test("ASCII dimensions, triangle count and computed normals",()=>{
 const m=parseSTL(encode(ascii));assert.equal(m.format,"ASCII STL");assert.equal(m.triangles,1);assert.deepEqual(m.dimensions,[2,3,0]);assert.equal(m.vertices.length,18);assert.equal(m.vertices[5],1);
 assert.ok(m.vertices.every(Number.isFinite));
});
test("binary with solid header is distinguished by exact byte length",()=>{
 const m=parseSTL(binary());assert.equal(m.format,"Binary STL");assert.deepEqual(m.dimensions,[2,3,0]);assert.equal(m.vertices[5],1);
});
test("malformed/truncated, nonfinite, and empty inputs rejected",()=>{
 assert.throws(()=>parseSTL(binary().slice(0,133)));
 assert.throws(()=>parseSTL(encode(ascii.replace("vertex 2","vertex NaN"))));
 assert.throws(()=>parseSTL(encode(ascii.replace("endsolid example",""))));
 assert.throws(()=>parseSTL(encode("solid empty\nendsolid empty\n")));
 const b=binary();new DataView(b).setFloat32(96,Infinity,true);assert.throws(()=>parseSTL(b));
 assert.throws(()=>parseSTL(new ArrayBuffer(0)));assert.throws(()=>parseSTL(new ArrayBuffer(64*1024*1024+1)));
});
test("degenerate triangle is finite and reported",()=>{
 const m=parseSTL(encode(ascii.replace("vertex 2 0 0","vertex 0 0 0")));assert.equal(m.degenerate,1);assert.ok(m.vertices.every(Number.isFinite));
});
test("triangle limit rejected before binary vertex allocation",()=>{
 const b=new ArrayBuffer(84+750001*50);new DataView(b).setUint32(80,750001,true);assert.throws(()=>parseSTL(b),/triangle count/);
});
const response=(url,mime="application/octet-stream",extra={})=>({type:"main_frame",method:"GET",tabId:1,statusCode:200,url,responseHeaders:[{name:"Content-Type",value:mime}],...extra});
test("direct STL, mixed case and query, MIME-only and encoded path",()=>{
 assert.ok(isSTLResponse(response("https://example.test/part.STL?x=1")));
 assert.ok(isSTLResponse(response("https://example.test/download","model/stl; charset=utf-8")));
 assert.ok(isSTLResponse(response("https://example.test/part%2Estl","text/plain")));
});
test("attachment, HTML, unrelated files, non-GET, partial and subresources remain untouched",()=>{
 assert.equal(isSTLResponse(response("https://github.com/a/b/blob/main/x.stl","text/html")),false);
 assert.equal(isSTLResponse(response("https://example.test/a.bin")),false);
 assert.equal(isSTLResponse(response("https://example.test/a.stl","model/stl",{responseHeaders:[{name:"Content-Type",value:"model/stl"},{name:"Content-Disposition",value:"attachment; filename=a.stl"}]})),false);
 for(const extra of [{method:"POST"},{type:"xmlhttprequest"},{tabId:-1},{statusCode:206},{statusCode:302}])assert.equal(isSTLResponse(response("https://example.test/a.stl","model/stl",extra)),false);
});
test("only ordinary HTTP(S) URLs; filename is safe",()=>{
 assert.equal(httpURL("file:///etc/a.stl"),null);assert.equal(httpURL("https://user:pass@example.test/a.stl"),null);
 assert.equal(stlPath("https://example.test/a.stl.zip"),false);
 assert.equal(safeFilename("https://example.test/my%20part.STL?secret=1"),"my part.STL");
 assert.equal(safeFilename("https://example.test/download"),"download.stl");
});
