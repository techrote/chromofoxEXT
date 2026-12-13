"use strict";
function createRenderer(canvas,vertices,onError){
  const gl=canvas.getContext("webgl",{antialias:true,alpha:false});
  if(!gl)throw new Error("WebGL is unavailable. You can still download the original STL.");
  const vs="attribute vec3 aPosition; attribute vec3 aNormal; uniform vec2 angles; uniform vec2 scale; uniform vec2 pan; varying vec3 normal; vec3 rotate(vec3 v){ v=vec3(v.x,v.z,-v.y); float c=cos(angles.x),s=sin(angles.x); v=vec3(c*v.x+s*v.z,v.y,-s*v.x+c*v.z); c=cos(angles.y);s=sin(angles.y);return vec3(v.x,c*v.y-s*v.z,s*v.y+c*v.z); } void main(){vec3 p=rotate(aPosition);normal=rotate(aNormal);gl_Position=vec4(p.xy*scale+pan,-p.z*0.25,1.0);}";
  const fs="precision mediump float; varying vec3 normal; void main(){vec3 n=normalize(normal);if(!gl_FrontFacing)n=-n;float light=0.30+0.70*max(dot(n,normalize(vec3(-0.35,0.65,1.0))),0.0);gl_FragColor=vec4(vec3(0.64,0.78,0.90)*light,1.0);}";
  function compile(type,source){
    const shader=gl.createShader(type);gl.shaderSource(shader,source);gl.compileShader(shader);
    if(!gl.getShaderParameter(shader,gl.COMPILE_STATUS)){const msg=gl.getShaderInfoLog(shader);gl.deleteShader(shader);throw new Error("WebGL shader failed: "+msg);}
    return shader;
  }
  const v=compile(gl.VERTEX_SHADER,vs),f=compile(gl.FRAGMENT_SHADER,fs),program=gl.createProgram();
  gl.attachShader(program,v);gl.attachShader(program,f);gl.linkProgram(program);gl.deleteShader(v);gl.deleteShader(f);
  if(!gl.getProgramParameter(program,gl.LINK_STATUS))throw new Error("WebGL program failed: "+gl.getProgramInfoLog(program));
  gl.useProgram(program);
  const buffer=gl.createBuffer();gl.bindBuffer(gl.ARRAY_BUFFER,buffer);gl.bufferData(gl.ARRAY_BUFFER,vertices,gl.STATIC_DRAW);
  if(gl.getError()!==gl.NO_ERROR)throw new Error("Model exceeds available graphics memory.");
  const position=gl.getAttribLocation(program,"aPosition"),normal=gl.getAttribLocation(program,"aNormal");
  gl.enableVertexAttribArray(position);gl.vertexAttribPointer(position,3,gl.FLOAT,false,24,0);
  gl.enableVertexAttribArray(normal);gl.vertexAttribPointer(normal,3,gl.FLOAT,false,24,12);
  const angles=gl.getUniformLocation(program,"angles"),scale=gl.getUniformLocation(program,"scale"),pan=gl.getUniformLocation(program,"pan");
  const vertexCount=vertices.length/6;
  let yaw=-0.60,pitch=0.38,zoom=0.90,px=0,py=0,scheduled=false,drag=null,lost=false;
  function draw(){
    scheduled=false;if(lost)return;
    const dpr=Math.min(2,window.devicePixelRatio||1),w=Math.max(1,Math.round(canvas.clientWidth*dpr)),h=Math.max(1,Math.round(canvas.clientHeight*dpr));
    if(canvas.width!==w||canvas.height!==h){canvas.width=w;canvas.height=h;}
    gl.viewport(0,0,w,h);gl.clearColor(0.094,0.125,0.157,1);gl.clearDepth(1);gl.enable(gl.DEPTH_TEST);gl.clear(gl.COLOR_BUFFER_BIT|gl.DEPTH_BUFFER_BIT);
    gl.uniform2f(angles,yaw,pitch);const m=Math.min(w,h);gl.uniform2f(scale,zoom*m/w,zoom*m/h);gl.uniform2f(pan,px,py);
    gl.drawArrays(gl.TRIANGLES,0,vertexCount);
  }
  function redraw(){if(!scheduled&&!lost){scheduled=true;requestAnimationFrame(draw);}}
  function fit(){zoom=0.90;px=py=0;redraw();}
  function reset(){yaw=-0.60;pitch=0.38;fit();}
  function changeZoom(factor){zoom=Math.max(0.05,Math.min(80,zoom*factor));redraw();}
  canvas.addEventListener("contextmenu",e=>e.preventDefault());
  canvas.addEventListener("pointerdown",e=>{
    if(drag||![0,1,2].includes(e.button))return;
    canvas.focus();canvas.setPointerCapture(e.pointerId);drag={id:e.pointerId,x:e.clientX,y:e.clientY,pan:e.shiftKey||e.button!==0};e.preventDefault();
  });
  canvas.addEventListener("pointermove",e=>{
    if(!drag||drag.id!==e.pointerId)return;
    const dx=e.clientX-drag.x,dy=e.clientY-drag.y;drag.x=e.clientX;drag.y=e.clientY;
    if(drag.pan||e.shiftKey){px+=2*dx/Math.max(1,canvas.clientWidth);py-=2*dy/Math.max(1,canvas.clientHeight);}
    else{yaw=(yaw+dx*.008)%(2*Math.PI);pitch=Math.max(-Math.PI/2,Math.min(Math.PI/2,pitch+dy*.008));}
    redraw();
  });
  for(const event of ["pointerup","pointercancel","lostpointercapture"])canvas.addEventListener(event,e=>{if(drag?.id===e.pointerId)drag=null;});
  canvas.addEventListener("wheel",e=>{e.preventDefault();const units=e.deltaMode===1?16:e.deltaMode===2?canvas.clientHeight:1;changeZoom(Math.exp(-Math.max(-1000,Math.min(1000,e.deltaY*units))*.001));},{passive:false});
  canvas.addEventListener("keydown",e=>{
    if(e.key==="+"||e.key==="=")changeZoom(1.15);
    else if(e.key==="-")changeZoom(1/1.15);
    else if(e.key==="Home")reset();
    else if(e.key==="ArrowLeft"){yaw-=.15;redraw();}
    else if(e.key==="ArrowRight"){yaw+=.15;redraw();}
    else if(e.key==="ArrowUp"){pitch=Math.min(Math.PI/2,pitch+.15);redraw();}
    else if(e.key==="ArrowDown"){pitch=Math.max(-Math.PI/2,pitch-.15);redraw();}
    else return;
    e.preventDefault();
  });
  canvas.addEventListener("webglcontextlost",e=>{e.preventDefault();lost=true;onError("Graphics context lost. Reload to restore the preview.");});
  const observer=new ResizeObserver(redraw);observer.observe(canvas);
  redraw();
  return {fit,reset};
}
