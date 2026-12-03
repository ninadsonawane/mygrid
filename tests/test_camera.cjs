const {test}=require('node:test');
const assert=require('node:assert/strict');
const camera=require('../frontend/static/network-camera.js');
const close=(a,b)=>assert.ok(Math.abs(a-b)<1e-9,`${a} != ${b}`);
test('zoom preserves the cursor anchor in screen space',()=>{
  const before={x:30,y:-10,w:300,h:180},anchor={x:85,y:37};
  const after=camera.zoom(before,2.4,anchor);
  close((anchor.x-before.x)/before.w,(anchor.x-after.x)/after.w);
  close((anchor.y-before.y)/before.h,(anchor.y-after.y)/after.h);
  close(after.w/after.h,600/360);
});
test('zoom out is the inverse of zoom in away from bounds',()=>{
  const before=camera.reset(),p={x:170,y:90};
  const after=camera.zoom(camera.zoom(before,3,p),1/3,p);
  for(const k of ['x','y','w','h'])close(after[k],before[k]);
});
test('extreme wheel input is bounded and never collapses the view',()=>{
  for(const factor of [1e50,1e-50]){
    const c=camera.zoom(camera.reset(),factor);assert.ok(c.w>0&&c.h>0);
    const z=600/c.w;assert.ok(z>=.6&&z<=64);
  }
});
test('panning moves the camera without modifying the zoom or original state',()=>{
  const before=camera.reset(),after=camera.pan(before,25,-17);
  assert.deepEqual(before,{x:0,y:0,w:600,h:360});
  assert.deepEqual(after,{x:-25,y:17,w:600,h:360});
});

test('wheel events before the next paint use the current cursor position', () => {
  const painted = camera.reset();
  const pending = camera.zoom(painted, 2, {x: 150, y: 90});
  // The second event arrives at 75% of the width and 25% of the height.
  const anchor = camera.reproject({x: 450, y: 90}, painted, pending);
  close(anchor.x, pending.x + .75 * pending.w);
  close(anchor.y, pending.y + .25 * pending.h);
  const after = camera.zoom(pending, 1.4, anchor);
  close((anchor.x - after.x) / after.w, .75);
  close((anchor.y - after.y) / after.h, .25);
});
