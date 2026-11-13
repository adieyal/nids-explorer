(() => {
  let disposeHover=()=>{};
  function initTrajectories() {
    disposeHover();disposeHover=()=>{};
    const root = document.querySelector('#trajectory-view');
    const canvas = document.querySelector('#trajectory-canvas');
    const dataNode = document.querySelector('#trajectory-data');
    const labelNode = document.querySelector('#trajectory-labels');
    if (!root || !(canvas instanceof HTMLCanvasElement) || !dataNode || !labelNode) return;
    const context = canvas.getContext('2d');
    if (!context) return;
    /** @typedef {{pid:number,states:string[]}} PersonPath */
    /** @type {{waves:number[], states:string[], people:PersonPath[], transitions:{from_wave:number,to_wave:number,source:string,target:string,count:number}[]}} */
    const data = JSON.parse(dataNode.textContent);
    /** @type {Record<string,string>} */
    const labels = JSON.parse(labelNode.textContent);
    const states = data.states;
    const peopleById = new Map(data.people.map(person=>[person.pid,person]));
    const colors = {employed:'#17634f', unemployed:'#b9762a', inactive:'#55788b', deceased:'#535b59', not_recorded:'#a49d8b', no_evidence:'#c0c8bc'};
    const dotOpacity=.95,mutedOpacity=.50;
    const width = 190 + data.waves.length * 235;
    const nodeWidth = 164;
    const stateRows = new Map(states.map((state,index)=>[state,index]));
    /** @type {number[][][]} */
    const members = data.waves.map(()=>states.map(()=>[]));
    data.people.forEach((person,index)=>person.states.forEach((state,wave)=>members[wave][stateRows.get(state)].push(index)));
    const maxima = states.map((_,row)=>Math.max(0,...members.map(groups=>groups[row].length)));
    const pitch = Math.max(1.2,Math.min(3,Math.sqrt(560*nodeWidth/Math.max(1,maxima.reduce((a,b)=>a+b,0)))));
    const columns = Math.floor(nodeWidth/pitch);
    const heights = maxima.map(count => Math.max(28,Math.ceil(count/columns)*pitch)+46);
    const tops = []; let bottom = 50;
    heights.forEach(height => { tops.push(bottom); bottom += height; });
    const ratio = Math.min(window.devicePixelRatio || 1,2);
    canvas.width = width*ratio; canvas.height = (bottom+15)*ratio;
    canvas.style.width = width+'px'; canvas.style.height = (bottom+15)+'px';
    context.scale(ratio,ratio);
    const personIndices = new Map(data.people.map((person,index)=>[person.pid,index]));
    const waveCount = data.waves.length;
    const xs = new Float32Array(data.people.length*waveCount);
    const ys = new Float32Array(data.people.length*waveCount);
    const nodes = data.waves.flatMap((wave,index)=>states.map((state,row)=>({
      wave,state,index,row,x:190+index*235,y:tops[row]+18,height:heights[row]-12,count:members[index][row].length
    })));
    const referenceInput=root.querySelector('#trajectory-reference');
    let referenceIndex=data.waves.indexOf(Number(referenceInput.value));
    /** @type {number[][][]} */
    const placed=data.waves.map(()=>states.map(()=>[]));
    function layout(){
      for(const groups of placed)for(const group of groups)group.length=0;
      const ranks=data.waves.map(()=>states.map(()=>0));
      // Reference groups already contain PID-ordered members. One pass places
      // each person in their actual group, keeping reference colours together.
      for(const group of members[referenceIndex])for(const index of group){
        const person=data.people[index];
        for(let wave=0;wave<waveCount;wave++){
          const row=stateRows.get(person.states[wave]),rank=ranks[wave][row]++;
          placed[wave][row][rank]=index;
          const slot=index*waveCount+wave;
          xs[slot]=194+wave*235+(rank%columns)*pitch;
          ys[slot]=tops[row]+41+Math.floor(rank/columns)*pitch;
        }
      }
    }
    /** @type {Set<number>|null} */ let selected = null;
    let selectedPerson = null;
    const status = root.querySelector('#trajectory-status');
    const detail = root.querySelector('#trajectory-detail');
    const personInput = root.querySelector('#trajectory-person');
    function curve(x1,y1,x2,y2) {
      context.beginPath();context.moveTo(x1,y1);context.bezierCurveTo(x1+75,y1,x2-75,y2,x2,y2);context.stroke();
    }
    const radius=Math.max(.45,pitch*.31)*ratio;
    const extent=Math.ceil(radius);
    /** @type {{dx:number,dy:number,coverage:number}[][]} */
    const kernels=[];
    // Small antialiased circle masks avoid sending hundreds of thousands of
    // vector arcs through the browser's deferred canvas rasteriser.
    for(let phaseY=0;phaseY<8;phaseY++)for(let phaseX=0;phaseX<8;phaseX++){
      const kernel=[];
      for(let dy=-extent;dy<=extent;dy++)for(let dx=-extent;dx<=extent;dx++){
        let inside=0;
        for(let sy=0;sy<8;sy++)for(let sx=0;sx<8;sx++){
          const x=dx+(sx+.5)/8-(phaseX+.5)/8,y=dy+(sy+.5)/8-(phaseY+.5)/8;
          if(x*x+y*y<=radius*radius)inside++;
        }
        if(inside)kernel.push({dx,dy,coverage:inside/64});
      }
      kernels.push(kernel);
    }
    const rgb=states.map(state=>[1,3,5].map(offset=>parseInt(colors[state].slice(offset,offset+2),16)));
    /** @type {Map<number,HTMLCanvasElement>} */
    const dotLayers=new Map();
    function dotLayer(){
      // A person highlight reuses the ordinary layer at reduced opacity.
      // Group selections still need a mask for their own member set.
      const group=selectedPerson===null ? selected : null;
      if(!group && dotLayers.has(referenceIndex))return dotLayers.get(referenceIndex);
      const layer=document.createElement('canvas');layer.width=canvas.width;layer.height=canvas.height;
      const layerContext=layer.getContext('2d');
      const pixelWidth=layer.width,pixelHeight=layer.height;
      const image=layerContext.createImageData(pixelWidth,pixelHeight),pixels=image.data;
      states.forEach((state,row)=>{
        const [red,green,blue]=rgb[row];
        for(const index of members[referenceIndex][row]){
          const pid=data.people[index].pid;
          const opacity=(!group || group.has(pid)) ? dotOpacity : mutedOpacity;
          for(let wave=0;wave<waveCount;wave++){
            const slot=index*waveCount+wave,cx=xs[slot]*ratio,cy=ys[slot]*ratio;
            const px=Math.floor(cx),py=Math.floor(cy);
            const kernel=kernels[Math.floor((cy-py)*8)*8+Math.floor((cx-px)*8)];
            for(const {dx,dy,coverage} of kernel){
              const x=px+dx,y=py+dy;if(x<0 || y<0 || x>=pixelWidth || y>=pixelHeight)continue;
              const offset=(y*pixelWidth+x)*4,alpha=coverage*opacity,previous=pixels[offset+3]/255;
              if(!previous){pixels[offset]=red;pixels[offset+1]=green;pixels[offset+2]=blue;pixels[offset+3]=alpha*255;continue;}
              if(pixels[offset]===red && pixels[offset+1]===green && pixels[offset+2]===blue){pixels[offset+3]=(alpha+previous*(1-alpha))*255;continue;}
              const combined=alpha+previous*(1-alpha);
              pixels[offset]=(red*alpha+pixels[offset]*previous*(1-alpha))/combined;
              pixels[offset+1]=(green*alpha+pixels[offset+1]*previous*(1-alpha))/combined;
              pixels[offset+2]=(blue*alpha+pixels[offset+2]*previous*(1-alpha))/combined;
              pixels[offset+3]=combined*255;
            }
          }
        }
      });
      layerContext.putImageData(image,0,0);
      if(!group)dotLayers.set(referenceIndex,layer);
      return layer;
    }
    const stage=document.createElement('div');stage.className='trajectory-stage';
    canvas.before(stage);stage.append(canvas);
    const hoverCanvas=document.createElement('canvas');hoverCanvas.className='trajectory-hover';
    hoverCanvas.width=canvas.width;hoverCanvas.height=canvas.height;
    hoverCanvas.style.width=canvas.style.width;hoverCanvas.style.height=canvas.style.height;
    hoverCanvas.setAttribute('aria-hidden','true');stage.append(hoverCanvas);
    const hoverContext=hoverCanvas.getContext('2d');hoverContext.scale(ratio,ratio);
    const tooltip=document.createElement('div');tooltip.className='trajectory-tooltip';tooltip.id='trajectory-hover-tip';
    tooltip.setAttribute('role','tooltip');tooltip.hidden=true;root.append(tooltip);
    canvas.setAttribute('aria-describedby',tooltip.id);
    const hoverEvents=new AbortController();
    let hoveredSlot=null,hoverBounds=null;
    function clearHover(){
      if(hoverBounds)hoverContext.clearRect(hoverBounds.x,hoverBounds.y,hoverBounds.size,hoverBounds.size);
      hoveredSlot=null;hoverBounds=null;tooltip.hidden=true;
    }
    disposeHover=()=>{clearHover();hoverEvents.abort();};
    // Each cluster is a regular grid. Check its nearest occupied grid cells
    // instead of scanning every dot on each mouse movement.
    function hitDot(x,y){
      let hit=null,distance=36;
      for(const node of nodes){
        if(!node.count || x<node.x-2 || x>node.x+nodeWidth+10)continue;
        const group=placed[node.index][node.row],lastRow=Math.floor((group.length-1)/columns);
        const gridY=(y-(tops[node.row]+41))/pitch;
        const rows=new Set([Math.max(0,Math.min(lastRow,Math.floor(gridY))),Math.max(0,Math.min(lastRow,Math.ceil(gridY)))]);
        // A short final row may be farther than the previous full row.
        if(group.length%columns)rows.add(Math.max(0,lastRow-1));
        for(const row of rows){
          const lastColumn=Math.min(columns-1,group.length-row*columns-1);
          const gridX=(x-(node.x+4))/pitch;
          const nearbyColumns=new Set([Math.max(0,Math.min(lastColumn,Math.floor(gridX))),Math.max(0,Math.min(lastColumn,Math.ceil(gridX)))]);
          for(const column of nearbyColumns){
            const index=group[row*columns+column],slot=index*waveCount+node.index;
            const delta=(xs[slot]-x)**2+(ys[slot]-y)**2;
            if(delta<distance || (hit && delta===distance && slot<hit.slot)){
              distance=delta;hit={index,slot,wave:node.index,x:xs[slot],y:ys[slot]};
            }
          }
        }
      }
      return hit;
    }
    function showHover(point){
      const rect=canvas.getBoundingClientRect(),hit=hitDot(point.clientX-rect.left,point.clientY-rect.top);
      if(!hit){clearHover();return;}
      if(hoveredSlot===hit.slot)return;
      clearHover();hoveredSlot=hit.slot;
      const person=data.people[hit.index],row=stateRows.get(person.states[referenceIndex]);
      const hoverRadius=selectedPerson===person.pid?4:Math.max(1.2,pitch*.45);
      hoverBounds={x:hit.x-hoverRadius-2,y:hit.y-hoverRadius-2,size:2*hoverRadius+4};
      hoverContext.fillStyle='rgb('+rgb[row].map(channel=>Math.round(channel*.60)).join(',')+')';
      hoverContext.beginPath();hoverContext.arc(hit.x,hit.y,hoverRadius,0,Math.PI*2);hoverContext.fill();
      tooltip.textContent='Person '+person.pid+' · Wave '+data.waves[hit.wave]+'\n'+labels[person.states[hit.wave]]+'\nClick to trace all four waves';
      tooltip.hidden=false;
      tooltip.style.left=Math.max(8,Math.min(rect.left+hit.x+14,innerWidth-tooltip.offsetWidth-8))+'px';
      tooltip.style.top=Math.max(8,Math.min(rect.top+hit.y+14,innerHeight-tooltip.offsetHeight-8))+'px';
    }
    canvas.addEventListener('pointermove',event=>{
      if(event.pointerType==='touch')return;
      const samples=event.getCoalescedEvents?.();
      showHover(samples?.[samples.length-1] || event);
    });
    canvas.addEventListener('pointerleave',clearHover);
    window.addEventListener('scroll',clearHover,{capture:true,signal:hoverEvents.signal});
    window.addEventListener('resize',clearHover,{signal:hoverEvents.signal});
    window.addEventListener('keydown',event=>{if(event.key==='Escape')clearHover();},{signal:hoverEvents.signal});
    function draw() {
      clearHover();
      context.clearRect(0,0,width,bottom+15);
      context.font='600 14px sans-serif';context.fillStyle='#182b27';
      data.waves.forEach((wave,index)=>context.fillText('Wave '+wave,190+index*235,28));
      context.font='12px sans-serif';
      states.forEach((state,row)=>{
        context.fillStyle=colors[state];context.fillRect(5,tops[row]+19,8,8);
        context.fillStyle='#334b40';
        const lines = labels[state].replace('Unemployed (strict + discouraged)','Unemployed').split(' ');
        let line='', y=tops[row]+27;
        for(const word of lines){if(context.measureText(line+' '+word).width>155){context.fillText(line,22,y);line=word;y+=16;}else line+=(line?' ':'')+word;}
        context.fillText(line,22,y);
      });
      context.globalAlpha=1;
      for(const node of nodes){
        context.fillStyle='#f3f6f2';context.fillRect(node.x-4,node.y-10,nodeWidth+12,node.height);
        context.strokeStyle='#aebdb3';context.lineWidth=1;context.strokeRect(node.x-4,node.y-10,nodeWidth+12,node.height);
      }
      if(selected){
        for(const pid of selected){
          const index=personIndices.get(pid);if(index===undefined)continue;
          const offset=index*waveCount;
          context.globalAlpha=selected.size===1?1:0.65;context.lineWidth=selected.size===1?2.5:1.2;context.strokeStyle=colors[peopleById.get(pid).states[referenceIndex]];
          for(let wave=1;wave<waveCount;wave++)curve(xs[offset+wave-1],ys[offset+wave-1],xs[offset+wave],ys[offset+wave]);
        }
      }
      context.globalAlpha=selectedPerson===null ? 1 : mutedOpacity/dotOpacity;
      context.drawImage(dotLayer(),0,0,canvas.width/ratio,canvas.height/ratio);
      if(selectedPerson!==null){
        const index=personIndices.get(selectedPerson),offset=index*waveCount;
        context.globalAlpha=dotOpacity;context.fillStyle=colors[data.people[index].states[referenceIndex]];context.beginPath();
        for(let wave=0;wave<waveCount;wave++){const slot=offset+wave;context.moveTo(xs[slot]+4,ys[slot]);context.arc(xs[slot],ys[slot],4,0,Math.PI*2);}
        context.fill();
      }
      context.globalAlpha=1;
      context.font='500 12px sans-serif';
      for(const node of nodes){
        const label=node.count.toLocaleString()+' people';
        context.fillStyle='#f3f6f2';context.fillRect(node.x+1,node.y-7,context.measureText(label).width+4,16);
        context.fillStyle='#2c4439';context.fillText(label,node.x+3,node.y+6);
      }
      root.dataset.referenceWave=String(data.waves[referenceIndex]);
      root.dataset.renderedPeople=String(data.people.length);
      root.dataset.selectedPeople=String(selected?selected.size:data.people.length);
    }
    function tracePerson() {
      const pid=Number(personInput.value.trim());const person=peopleById.get(pid);
      if(!person){status.textContent='This ID is not in the original cohort.';return;}
      status.textContent='Tracing person '+pid+' across all '+data.waves.length+' waves.';
      if(selectedPerson===pid)return;
      selected=new Set([pid]);selectedPerson=pid;detail.replaceChildren();
      const link=document.createElement('a');link.href=root.dataset.personUrl.replace('/people/0','/people/'+pid);link.textContent='Open person '+pid;
      const path=document.createElement('p');path.textContent=person.states.map((s,i)=>'Wave '+data.waves[i]+': '+labels[s]).join(' → ');
      detail.append(link,path);draw();
    }
    root.querySelector('#trace-person').addEventListener('click',tracePerson);
    personInput.addEventListener('keydown',event=>{if(event.key==='Enter'){event.preventDefault();tracePerson();}});
    root.querySelector('#reset-trajectories').addEventListener('click',()=>{selected=null;selectedPerson=null;detail.replaceChildren();status.textContent='All '+data.people.length.toLocaleString()+' original people shown at every wave.';draw();});
    const transitionButton=root.querySelector('#trace-transition');
    function traceTransition(){
      const wave=Number(root.querySelector('#trajectory-wave').value),index=data.waves.indexOf(wave);
      const source=root.querySelector('#trajectory-source').value,target=root.querySelector('#trajectory-target').value;
      selected=new Set(data.people.filter(p=>p.states[index]===source && p.states[index+1]===target).map(p=>p.pid));selectedPerson=null;
      detail.replaceChildren();status.textContent=selected.size.toLocaleString()+' original people: '+labels[source]+' in wave '+wave+' → '+labels[target]+' in wave '+(wave+1)+'. Their complete paths are highlighted.';draw();
    }
    if(transitionButton){transitionButton.addEventListener('click',traceTransition);for(const input of root.querySelectorAll('#trajectory-wave,#trajectory-source,#trajectory-target'))input.addEventListener('change',traceTransition);}
    const choices=document.createElement('datalist');choices.id='trajectory-person-options';personInput.setAttribute('list',choices.id);personInput.after(choices);
    personInput.addEventListener('input',()=>{const prefix=personInput.value.trim();choices.replaceChildren(...data.people.filter(p=>String(p.pid).startsWith(prefix)).slice(0,8).map(p=>{const option=document.createElement('option');option.value=String(p.pid);return option;}));if(data.people.some(p=>String(p.pid)===prefix))tracePerson();});
    canvas.addEventListener('click',event=>{
      const rect=canvas.getBoundingClientRect(),hit=hitDot(event.clientX-rect.left,event.clientY-rect.top);
      if(hit){
        personInput.value=String(data.people[hit.index].pid);tracePerson();
        // Details may grow above the diagram. Keep the clicked dots stationary.
        window.scrollBy(0,canvas.getBoundingClientRect().top-rect.top);
      }
    });
    function referenceChanged(){
      referenceIndex=data.waves.indexOf(Number(referenceInput.value));layout();
      root.querySelector('#trajectory-colour-note').textContent='Dot and highlighted path colours show each person’s group in wave '+data.waves[referenceIndex]+', retained across every wave. Rows show their group in the wave above each column.';
      const legend=root.querySelector('#trajectory-legend');legend.replaceChildren(...states.map(state=>{const item=document.createElement('span');const swatch=document.createElement('i');swatch.style.backgroundColor=colors[state];swatch.setAttribute('aria-hidden','true');item.append(swatch,document.createTextNode(labels[state]));return item;}));draw();
    }
    referenceInput.addEventListener('change',referenceChanged);referenceChanged();
    status.textContent='All '+data.people.length.toLocaleString()+' original people shown at every wave. Choose a transition to reveal the full paths of that group.';
  }
  initTrajectories();
  document.addEventListener('nids:navigate',initTrajectories);
})();
