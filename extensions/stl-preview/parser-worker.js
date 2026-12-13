"use strict";
importScripts("parser.js");
self.onmessage=({data})=>{
  try{
    const model=parseSTL(data);
    self.postMessage({model},[model.vertices.buffer]);
  }catch(error){self.postMessage({error:error instanceof Error?error.message:String(error)});}
};
