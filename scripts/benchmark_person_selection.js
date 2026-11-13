// Run this function through the browser's Playwright code tool.
async (page) => {
  await page.goto('http://127.0.0.1:8766/cohort?wave=3');
  await page.waitForFunction(()=>document.querySelector('#trajectory-view')?.dataset.renderedPeople==='42736');
  await page.locator('#trajectory-canvas').scrollIntoViewIfNeeded();
  const requests=[];
  const record=request=>requests.push(request.url());
  page.on('request',record);
  let result;
  try {
    result=await page.evaluate(async()=>{
      const canvas=document.querySelector('#trajectory-canvas'),context=canvas.getContext('2d');
      const proto=CanvasRenderingContext2D.prototype,upload=proto.putImageData;
      let uploads=0;
      proto.putImageData=function(...args){uploads++;return upload.apply(this,args);};
      const samples=[];
      try {
        for(const dx of [0,4,8,12]){
          await new Promise(resolve=>requestAnimationFrame(resolve));
          const rect=canvas.getBoundingClientRect(),start=performance.now();
          canvas.dispatchEvent(new MouseEvent('click',{bubbles:true,clientX:rect.left+194+dx,clientY:rect.top+91}));
          context.getImageData(0,0,1,1);
          const paintedMs=performance.now()-start;
          const shift=canvas.getBoundingClientRect().top-rect.top;
          await new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve)));
          samples.push({pid:document.querySelector('#trajectory-person').value,paintedMs:Math.round(paintedMs),twoFramesMs:Math.round(performance.now()-start),shiftPx:Math.round(shift)});
        }
        return {samples,bitmapUploads:uploads};
      } finally {proto.putImageData=upload;}
    });
  } finally {page.off('request',record);}
  if(new Set(result.samples.map(sample=>sample.pid)).size!==4)throw new Error('Did not select four distinct people');
  if(result.bitmapUploads!==0)throw new Error('Person clicks rebuilt dot bitmaps');
  if(result.samples.some(sample=>sample.paintedMs>50 || Math.abs(sample.shiftPx)>1))throw new Error('Click paint or layout shift exceeds budget: '+JSON.stringify(result));
  if(requests.length)throw new Error('Dot click made a network request');
  return {...result,networkRequests:requests.length};
}
