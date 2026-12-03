/* Linked SVG camera. Pure geometry also runs under Node for verification. */
(function(root){
  function zoom(camera,factor,anchor){
    const old=600/camera.w,z=Math.min(64,Math.max(.6,old*factor)),ratio=old/z;
    const p=anchor||{x:camera.x+camera.w/2,y:camera.y+camera.h/2};
    return {x:p.x-(p.x-camera.x)*ratio,y:p.y-(p.y-camera.y)*ratio,w:600/z,h:360/z};
  }
  function pan(camera,dx,dy){return {...camera,x:camera.x-dx,y:camera.y-dy};}
  // Transfer a point between viewports at the same normalized screen position.
  function reproject(point, from, to) {
    return {
      x: to.x + (point.x - from.x) * to.w / from.w,
      y: to.y + (point.y - from.y) * to.h / from.h
    };
  }
  const api={zoom,pan,reproject,reset:()=>({x:0,y:0,w:600,h:360})};
  if(typeof module!=='undefined'&&module.exports)module.exports=api;
  else root.NetworkCamera=api;
})(typeof window!=='undefined'?window:this);
