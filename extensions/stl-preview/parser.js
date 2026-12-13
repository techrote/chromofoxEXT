"use strict";
function parseSTL(buffer) {
  const MAX_BYTES=64*1024*1024, MAX_TRIANGLES=750000;
  if (!(buffer instanceof ArrayBuffer) || buffer.byteLength===0 || buffer.byteLength>MAX_BYTES) throw new Error("STL must be between 1 byte and 64 MiB.");
  const view=new DataView(buffer);
  let positions, used=0, count=0, format;
  const min=[Infinity,Infinity,Infinity], max=[-Infinity,-Infinity,-Infinity];
  function put(v) {
    if (!Number.isFinite(v) || Math.abs(v)>1e100) throw new Error("Non-finite or out-of-range vertex.");
    if (used===positions.length) {
      const next=new Float64Array(Math.min(MAX_TRIANGLES*9,Math.max(9,positions.length*2)));
      if(next.length<=used) throw new Error("Triangle limit exceeded.");
      next.set(positions); positions=next;
    }
    const axis=used%3; positions[used++]=v;
    min[axis]=Math.min(min[axis],v); max[axis]=Math.max(max[axis],v);
  }
  const declared=buffer.byteLength>=84?view.getUint32(80,true):0;
  if (buffer.byteLength>=84 && 84+declared*50===buffer.byteLength) {
    if (!declared || declared>MAX_TRIANGLES) throw new Error("Binary STL triangle count is outside the supported range.");
    count=declared; format="Binary STL"; positions=new Float64Array(count*9);
    for(let i=0;i<count;i++) {
      const start=84+i*50+12;
      for(let j=0;j<9;j++) put(view.getFloat32(start+j*4,true));
    }
  } else {
    format="ASCII STL";
    const input=new TextDecoder("utf-8",{fatal:true}).decode(buffer);
    const header=/^\s*solid(?:[ \t]+[^\r\n]*)?[ \t]*(?:\r\n|\r|\n)/i.exec(input);
    if(!header) throw new Error("Not a recognized STL, or binary length/count is inconsistent.");
    const words=/\S+/g; words.lastIndex=header[0].length;
    const next=()=>{const m=words.exec(input);return m?m[0]:null;};
    const expect=(word)=>{const actual=next();if(actual===null||actual.toLowerCase()!==word)throw new Error("Malformed ASCII STL: expected "+word+".");};
    const number=()=>{const t=next();if(t===null||!/^[-+]?(?:\d+(?:\.\d*)?|\.\d+)(?:e[-+]?\d+)?$/i.test(t))throw new Error("Invalid ASCII STL number.");const n=Number(t);if(!Number.isFinite(n)||Math.abs(n)>1e100)throw new Error("Out-of-range ASCII STL number.");return n;};
    positions=new Float64Array(9*1024);
    let ended=false;
    for(let t=next();t!==null;t=next()) {
      if(t.toLowerCase()==="endsolid") {
        if(!/^[^\r\n]*(?:\r\n|\r|\n)?\s*$/.test(input.slice(words.lastIndex))) throw new Error("Unexpected content after endsolid.");
        ended=true;break;
      }
      if(t.toLowerCase()!=="facet") throw new Error("Malformed ASCII STL: expected facet or endsolid.");
      if(++count>MAX_TRIANGLES) throw new Error("Triangle limit exceeded.");
      expect("normal");number();number();number();expect("outer");expect("loop");
      for(let v=0;v<3;v++){expect("vertex");put(number());put(number());put(number());}
      expect("endloop");expect("endfacet");
    }
    if(!ended||!count) throw new Error("ASCII STL is empty or missing endsolid.");
  }
  const dimensions=max.map((v,i)=>v-min[i]);
  const center=min.map((v,i)=>v+dimensions[i]/2);
  const radius=Math.hypot(...dimensions)/2||1;
  const vertices=new Float32Array(count*18);
  let degenerate=0;
  for(let f=0;f<count;f++){
    const from=f*9,to=f*18;
    for(let v=0;v<3;v++)for(let a=0;a<3;a++)vertices[to+v*6+a]=(positions[from+v*3+a]-center[a])/radius;
    const ux=vertices[to+6]-vertices[to],uy=vertices[to+7]-vertices[to+1],uz=vertices[to+8]-vertices[to+2];
    const vx=vertices[to+12]-vertices[to],vy=vertices[to+13]-vertices[to+1],vz=vertices[to+14]-vertices[to+2];
    let nx=uy*vz-uz*vy,ny=uz*vx-ux*vz,nz=ux*vy-uy*vx;
    const length=Math.hypot(nx,ny,nz);
    if(length===0){degenerate++;nx=0;ny=0;nz=1;}else{nx/=length;ny/=length;nz/=length;}
    for(let v=0;v<3;v++){vertices[to+v*6+3]=nx;vertices[to+v*6+4]=ny;vertices[to+v*6+5]=nz;}
  }
  return {vertices,triangles:count,format,dimensions,min,max,degenerate};
}
if (typeof module !== "undefined") module.exports={parseSTL};
