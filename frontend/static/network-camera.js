/* Linked SVG camera. Pure geometry also runs under Node for verification. */
(function(root){
  function zoom(camera,factor,anchor){
    const old=600/camera.w,z=Math.min(64,Math.max(.6,old*factor)),ratio=old/z;
    const p=anchor||{x:camera.x+camera.w/2,y:camera.y+camera.h/2};
    return {x:p.x-(p.x-camera.x)*ratio,y:p.y-(p.y-camera.y)*ratio,w:600/z,h:360/z};
  }
  function pan(camera,dx,dy){return {...camera,x:camera.x-dx,y:camera.y-dy};}
  const api={zoom,pan,reset:()=>({x:0,y:0,w:600,h:360})};
  if(typeof module!=='undefined'&&module.exports)module.exports=api;
  else root.NetworkCamera=api;
})(typeof window!=='undefined'?window:this);
