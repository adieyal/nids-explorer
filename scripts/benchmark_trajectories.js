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
      const input=document.querySelector('#trajectory-reference');
      const canvas=document.querySelector('#trajectory-canvas'),context=canvas.getContext('2d');
      const data=JSON.parse(document.querySelector('#trajectory-data').textContent);
      const samples=[];
      for(const pass of [1,2])for(const wave of data.waves){
        await new Promise(resolve=>requestAnimationFrame(resolve));
        input.value=String(wave);
        const start=performance.now();
        input.dispatchEvent(new Event('change',{bubbles:true}));
        const handlerMs=performance.now()-start;
        // Canvas defers rasterisation: handler time alone misses the real cost.
        context.getImageData(0,0,1,1);
        const paintedMs=performance.now()-start;
        await new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve)));
        samples.push({pass,wave,handlerMs:Math.round(handlerMs),paintedMs:Math.round(paintedMs),twoFramesMs:Math.round(performance.now()-start)});
        if(document.querySelector('#trajectory-view').dataset.referenceWave!==String(wave))throw new Error('Wrong reference wave');
      }
      return {people:data.people.length,dots:data.people.length*data.waves.length,samples};
    });
  } finally {page.off('request',record);}
  const cached=result.samples.filter(sample=>sample.pass===2).map(sample=>sample.paintedMs).sort((a,b)=>a-b);
  const median=(cached[1]+cached[2])/2;
  if(requests.length)throw new Error('Reference change made a network request');
  if(median>75 || result.samples.some(sample=>sample.paintedMs>200))throw new Error('Reference paint exceeds budget: '+JSON.stringify(result));
  return {...result,cachedPaintMedianMs:median,networkRequests:requests.length};
}
