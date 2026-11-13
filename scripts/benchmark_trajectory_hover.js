// Run this function through the browser's Playwright code tool.
async (page) => {
  await page.goto('http://127.0.0.1:8766/cohort?wave=3');
  await page.waitForFunction(()=>document.querySelector('#trajectory-view')?.dataset.renderedPeople==='42736');
  await page.locator('#trajectory-canvas').scrollIntoViewIfNeeded();
  await page.evaluate(()=>new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve))));
  const result=await page.evaluate(async()=>{
    const canvas=document.querySelector('#trajectory-canvas'),context=canvas.getContext('2d');
    const overlay=document.querySelector('.trajectory-hover').getContext('2d');
    const clear=context.clearRect,upload=CanvasRenderingContext2D.prototype.putImageData,fill=overlay.fill;
    const raf=window.requestAnimationFrame;
    let redraws=0,uploads=0,hoverPaints=0,scheduledFrames=0;
    context.clearRect=function(...args){redraws++;return clear.apply(this,args);};
    CanvasRenderingContext2D.prototype.putImageData=function(...args){uploads++;return upload.apply(this,args);};
    overlay.fill=function(...args){hoverPaints++;return fill.apply(this,args);};
    window.requestAnimationFrame=callback=>{scheduledFrames++;return raf.call(window,callback);};
    try {
      const rect=canvas.getBoundingClientRect();
      const durations=[];
      for(let i=0;i<200;i++){
        const start=performance.now();
        canvas.dispatchEvent(new PointerEvent('pointermove',{pointerType:'mouse',clientX:rect.left+194+(i%13),clientY:rect.top+91}));
        durations.push(performance.now()-start);
        if(document.querySelector('.trajectory-tooltip').hidden)throw new Error('Hover feedback waits for another frame');
      }
      durations.sort((a,b)=>a-b);
      const paintsBefore=hoverPaints;
      for(let i=0;i<20;i++)canvas.dispatchEvent(new PointerEvent('pointermove',{pointerType:'mouse',clientX:rect.left+198,clientY:rect.top+91}));
      if(hoverPaints!==paintsBefore)throw new Error('Moving within the same dot repainted it');
      await new Promise(resolve=>raf.call(window,resolve));
      const tooltip=document.querySelector('.trajectory-tooltip');
      const text=tooltip.textContent;
      if(tooltip.hidden || !text.includes('Wave 1'))throw new Error('Missing hovered person/wave');
      if(!hoverPaints || redraws || uploads || scheduledFrames)throw new Error('Hover repainted the chart or scheduled a delayed frame');
      if(durations[190]>8)throw new Error('Hover event p95 exceeded 8ms');
      window.dispatchEvent(new KeyboardEvent('keydown',{key:'Escape'}));
      if(!tooltip.hidden)throw new Error('Escape did not dismiss hover');
      return {moves:200,hoverPaints,scheduledFrames,baseRedraws:redraws,bitmapUploads:uploads,medianMs:durations[100],p95Ms:durations[190],text};
    } finally {
      context.clearRect=clear;CanvasRenderingContext2D.prototype.putImageData=upload;overlay.fill=fill;window.requestAnimationFrame=raf;
    }
  });
  await page.locator('#trajectory-canvas').hover({position:{x:194,y:91}});
  await page.locator('.trajectory-tooltip').waitFor({state:'visible'});
  const hovered=await page.locator('.trajectory-tooltip').innerText();
  await page.locator('#trajectory-canvas').click({position:{x:194,y:91}});
  const selected=await page.locator('#trajectory-person').inputValue();
  if(!hovered.includes('Person '+selected+' ·'))throw new Error('Click selected a different person from hover');
  return {...result,hoverAndClickAgree:true};
}
