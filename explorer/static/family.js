(() => {
  const ns='http://www.w3.org/2000/svg';
  let story=null,requestedWave=null,frame=0,transitionId=0,loadingSummary=null;
  const choices=new Map();
  const nodes=svg=>new Map(svg?[...svg.querySelectorAll('g[data-person-id]:not(.family-exiting)')].map(node=>[node.dataset.personId,node]):[]);
  const edges=svg=>new Map(svg?[...svg.querySelectorAll('g[data-source]:not(.family-exiting)')].map(edge=>[edge.id,edge]):[]);
  const text=node=>[...node.querySelectorAll('text')].map(e=>e.textContent.toLowerCase()).join('|');
  function centre(diagram){
    const person=diagram.querySelector('#family-person-'+diagram.dataset.focusPerson);
    if(!person || diagram.scrollWidth<=diagram.clientWidth)return;
    const card=person.getBoundingClientRect(),box=diagram.getBoundingClientRect();
    diagram.scrollLeft+=card.left-box.left-(diagram.clientWidth-card.width)/2;
  }
  function rect(node){const b=node.getBBox();return {x:b.x,y:b.y,width:b.width,height:b.height};}
  function screenRect(bounds,inverse){
    const first=new DOMPoint(bounds.left,bounds.top).matrixTransform(inverse);
    const last=new DOMPoint(bounds.right,bounds.bottom).matrixTransform(inverse);
    return {x:first.x,y:first.y,width:last.x-first.x,height:last.y-first.y};
  }
  function interpolate(a,b,t){return {x:a.x+(b.x-a.x)*t,y:a.y+(b.y-a.y)*t,width:a.width+(b.width-a.width)*t,height:a.height+(b.height-a.height)*t};}
  function position(node,current,target){
    node.setAttribute('transform',`translate(${current.x} ${current.y}) scale(${current.width/target.width} ${current.height/target.height}) translate(${-target.x} ${-target.y})`);
  }
  function prepareEdges(svg){
    if(!svg || svg.querySelector('#family-story-markers'))return;
    const defs=document.createElementNS(ns,'defs');defs.id='family-story-markers';
    for(const [kind,color] of [['mother','#17634f'],['father','#39779a']]){
      const marker=document.createElementNS(ns,'marker');marker.id='family-story-arrow-'+kind;
      for(const [key,value] of Object.entries({viewBox:'0 0 10 10',refX:'9',refY:'5',markerWidth:'7',markerHeight:'7',orient:'auto',markerUnits:'userSpaceOnUse'}))marker.setAttribute(key,value);
      const path=document.createElementNS(ns,'path');path.setAttribute('d','M 0 0 L 10 5 L 0 10 z');path.setAttribute('fill',color);marker.append(path);defs.append(marker);
    }
    svg.prepend(defs);
    for(const edge of edges(svg).values()){
      edge.querySelectorAll('polygon').forEach(e=>e.remove());
      if(['mother','father'].includes(edge.dataset.kind)){
        edge.querySelector('path')?.setAttribute('marker-end','url(#family-story-arrow-'+edge.dataset.kind+')');
        edge.querySelectorAll('text').forEach(e=>e.remove());
      }
      // Head roles are already written on each card; repeated edge labels overlap.
      if(edge.dataset.kind==='head')edge.querySelectorAll('text').forEach(e=>e.remove());
    }
  }
  function positionEdge(edge,positions){
    const a=positions.get(edge.dataset.source),b=positions.get(edge.dataset.target);if(!a || !b)return;
    const horizontal=['married','cohabiting','partner'].includes(edge.dataset.kind) || Math.abs(a.y-b.y)<10;
    let x1,y1,x2,y2,c1x,c1y,c2x,c2y;
    if(horizontal){
      const right=b.x>=a.x;x1=right?a.x+a.width:a.x;x2=right?b.x:b.x+b.width;y1=a.y+a.height/2;y2=b.y+b.height/2;
      c1x=c2x=(x1+x2)/2;c1y=y1;c2y=y2;
    }else{
      const below=b.y>=a.y;x1=a.x+a.width/2;x2=b.x+b.width/2;y1=below?a.y+a.height:a.y;y2=below?b.y:b.y+b.height;
      c1y=c2y=(y1+y2)/2;c1x=x1;c2x=x2;
    }
    edge.querySelector('path')?.setAttribute('d',`M${x1},${y1} C${c1x},${c1y} ${c2x},${c2y} ${x2},${y2}`);
    const label=edge.querySelector('text');if(label){label.setAttribute('x',(x1+x2)/2);label.setAttribute('y',(y1+y2)/2-7);label.setAttribute('text-anchor','middle');}
  }
  function normalize(svg){
    prepareEdges(svg);const positions=new Map([...nodes(svg)].map(([pid,node])=>[pid,rect(node)]));
    for(const edge of edges(svg).values())positionEdge(edge,positions);
  }
  function remember(){
    if(story?.dataset.hhid)choices.set(Number(story.dataset.wave),story.dataset.hhid);
  }
  function initialize(event){
    if(event?.detail?.familyHandled)return;
    cancelAnimationFrame(frame);frame=0;transitionId++;
    const next=document.querySelector('[data-household-story]');
    if(next?.dataset.personId!==story?.dataset.personId)choices.clear();
    story=next;requestedWave=story?Number(story.dataset.wave):null;loadingSummary=null;remember();
    if(story)story.dataset.animating='false';
    for(const diagram of document.querySelectorAll('.family-diagram[data-focus-person]'))centre(diagram);
    if(story)normalize(story.querySelector('.family-diagram svg'));
  }
  function describeChanges(container,before,after,oldEdges,newEdges,label){
    const added=[...after.keys()].filter(pid=>!before.has(pid));
    const removed=[...before.keys()].filter(pid=>!after.has(pid));
    const updated=[...after.keys()].filter(pid=>before.has(pid)&&text(before.get(pid))!==text(after.get(pid)));
    const addedLinks=[...newEdges.keys()].filter(id=>!oldEdges.has(id));
    const removedLinks=[...oldEdges.keys()].filter(id=>!newEdges.has(id));
    container.replaceChildren();const line=document.createElement('p');
    line.textContent=`${label}: ${added.length} newly shown · ${removed.length} no longer shown · ${updated.length} records updated · ${addedLinks.length} links added / ${removedLinks.length} removed`;
    container.append(line);
    const details=document.createElement('details'),summary=document.createElement('summary');summary.textContent='See what changed';details.append(summary);
    for(const [label,ids,map] of [['Newly shown',added,after],['No longer shown',removed,before],['Updated records',updated,after]]){
      if(!ids.length)continue;const row=document.createElement('p');row.append(document.createTextNode(label+': '));
      ids.forEach((pid,index)=>{if(index)row.append(document.createTextNode(', '));const source=map.get(pid).querySelector('a'),link=document.createElement('a');link.textContent='Person '+pid;
        const href=source?.getAttribute('href')||source?.getAttribute('xlink:href');if(href)link.href=href;row.append(link);});details.append(row);
    }
    for(const [label,ids,map] of [['Links added',addedLinks,newEdges],['Links no longer shown',removedLinks,oldEdges]]){
      if(!ids.length)continue;const list=document.createElement('ul');const title=document.createElement('p');title.textContent=label;details.append(title);
      for(const id of ids){const edge=map.get(id),item=document.createElement('li');item.textContent=edge.dataset.source+' → '+edge.dataset.target+': '+edge.dataset.label;list.append(item);}details.append(list);
    }
    if(added.length||removed.length||updated.length||addedLinks.length||removedLinks.length)container.append(details);
  }
  function update(next){
    const chart=story.querySelector('.family-diagram'),nextChart=next.querySelector('.family-diagram');if(!chart || !nextChart)return false;
    const oldTop=chart.getBoundingClientRect().top,oldScroll=chart.scrollTop,oldLeft=chart.scrollLeft;
    const oldSvg=chart.querySelector('svg:not(.family-scene-exit)'),newSvg=nextChart.querySelector('svg');
    const before=nodes(oldSvg),after=nodes(newSvg),oldEdges=edges(oldSvg),newEdges=edges(newSvg);
    const visual=new Map(oldSvg?[...oldSvg.querySelectorAll('g[data-person-id]')].map(node=>[node.dataset.personId,{node,bounds:node.getBoundingClientRect(),opacity:Number(getComputedStyle(node).opacity)}]):[]);
    const from=Number(story.dataset.wave),to=Number(next.dataset.wave);
    const label=from!==to?`Wave ${from} → ${to}`:(story.dataset.hhid===next.dataset.hhid?`Wave ${to} roster view`:`Wave ${to}: household ${story.dataset.hhid} → ${next.dataset.hhid}`);
    const activePerson=document.activeElement?.closest?.('g[data-person-id]')?.dataset.personId;
    const activeWave=document.activeElement?.closest?.('[aria-label="Household snapshot wave"]');
    cancelAnimationFrame(frame);frame=0;const currentTransition=++transitionId;
    const changesOpen=story.querySelector('#household-changes details')?.open;
    const disclosures=[...story.querySelectorAll('details[open]')].map(e=>e.className);
    for(const disclosure of next.querySelectorAll('details'))if(disclosures.includes(disclosure.className))disclosure.open=true;
    const changeHost=next.querySelector('#household-changes');
    // Capture textual differences before common node contents adopt the new data.
    if(oldSvg && newSvg)describeChanges(changeHost,before,after,oldEdges,newEdges,label);
    else{
      const line=document.createElement('p');
      line.textContent=newSvg?`Showing the household in wave ${to}; no displayed family in wave ${from} to compare.`:
        (Number(next.dataset.householdCount)>1 && !next.dataset.hhid?`Choose a household in wave ${to} to compare its structure.`:
          (next.dataset.hhid?`No people in the selected roster view for wave ${to}.`:`No household association is recorded in wave ${to}.`));
      changeHost.replaceChildren(line);
    }
    if(changesOpen && changeHost.querySelector('details'))changeHost.querySelector('details').open=true;
    const removed=[...before.keys()].filter(pid=>!after.has(pid));
    const added=new Set([...after.keys()].filter(pid=>!before.has(pid)));
    const ghostNodes=[];
    for(const pid of removed){
      const ghost=visual.get(pid).node.cloneNode(true);ghost.classList.add('family-exiting');ghost.removeAttribute('id');ghost.setAttribute('aria-hidden','true');
      ghost.querySelectorAll('[id]').forEach(e=>e.removeAttribute('id'));
      ghost.querySelectorAll('a').forEach(e=>{e.removeAttribute('href');e.removeAttribute('xlink:href');e.setAttribute('tabindex','-1');});
      ghostNodes.push({pid,node:ghost,bounds:visual.get(pid).bounds});
    }
    for(const [pid,node] of after){
      const previous=visual.get(pid)?.node;if(!previous)continue;
      for(const attribute of previous.getAttributeNames())previous.removeAttribute(attribute);
      for(const attribute of node.getAttributeNames())previous.setAttribute(attribute,node.getAttribute(attribute));
      previous.style.opacity='';previous.replaceChildren(...node.childNodes);node.replaceWith(previous);after.set(pid,previous);
    }
    const marker=document.createElement('div');nextChart.replaceWith(marker);
    chart.replaceChildren(...nextChart.childNodes);
    for(const attribute of chart.getAttributeNames())chart.removeAttribute(attribute);
    for(const attribute of nextChart.getAttributeNames())chart.setAttribute(attribute,nextChart.getAttribute(attribute));
    story.replaceChildren(...next.childNodes);marker.replaceWith(chart);
    for(const attribute of [...story.attributes])if(attribute.name.startsWith('data-'))story.removeAttribute(attribute.name);
    for(const attribute of next.attributes)if(attribute.name.startsWith('data-'))story.setAttribute(attribute.name,attribute.value);
    requestedWave=to;loadingSummary=null;remember();
    centre(chart);chart.scrollTop=oldScroll;
    window.scrollBy(0,chart.getBoundingClientRect().top-oldTop);
    if(activePerson || activeWave){
      const focus=after.get(activePerson)?.querySelector('a')||story.querySelector('[aria-label="Household snapshot wave"] [aria-current]');
      focus?.focus({preventScroll:true});
    }
    if(!newSvg){
      story.dataset.animating='false';
      if(oldSvg && !matchMedia('(prefers-reduced-motion: reduce)').matches){
        const owner=story,leaving=oldSvg.cloneNode(true);leaving.classList.add('family-scene-exit');leaving.setAttribute('aria-hidden','true');
        leaving.querySelectorAll('a').forEach(a=>a.setAttribute('tabindex','-1'));
        chart.append(leaving);chart.scrollLeft=oldLeft;chart.scrollTop=oldScroll;owner.dataset.animating='true';
        leaving.animate([{opacity:1},{opacity:0}],{duration:180,easing:'ease-out',fill:'forwards'}).finished.then(()=>{
          leaving.remove();if(transitionId===currentTransition)owner.dataset.animating='false';
        });
      }
      return true;
    }
    const graph=newSvg.querySelector('g.graph');prepareEdges(newSvg);
    const inverse=graph.getScreenCTM().inverse();
    const targets=new Map([...after].map(([pid,node])=>[pid,rect(node)]));
    const starts=new Map([...after].map(([pid,node])=>[pid,visual.has(pid)?screenRect(visual.get(pid).bounds,inverse):targets.get(pid)]));
    for(const [pid,node] of after){node.classList.toggle('family-entering',added.has(pid));}
    const ghostTargets=new Map();
    for(const ghost of ghostNodes){graph.append(ghost.node);ghost.node.removeAttribute('transform');ghostTargets.set(ghost.pid,rect(ghost.node));ghost.start=screenRect(ghost.bounds,inverse);}
    const outgoing=[];
    for(const [id,edge] of oldEdges)if(!newEdges.has(id)){
      const ghost=edge.cloneNode(true);ghost.removeAttribute('id');ghost.classList.add('family-exiting');ghost.setAttribute('aria-hidden','true');
      graph.insertBefore(ghost,graph.firstChild);outgoing.push(ghost);
    }
    const duration=matchMedia('(prefers-reduced-motion: reduce)').matches?0:180;
    const started=performance.now();story.dataset.animating='true';
    function paint(now){
      if(currentTransition!==transitionId)return;
      const t=duration?Math.min(1,(now-started)/duration):1,eased=1-(1-t)**3;
      const positions=new Map();
      for(const [pid,node] of after){
        const current=interpolate(starts.get(pid),targets.get(pid),eased);positions.set(pid,current);position(node,current,targets.get(pid));
        node.style.opacity=String(visual.has(pid)?visual.get(pid).opacity+(1-visual.get(pid).opacity)*eased:eased);
      }
      for(const ghost of ghostNodes){positions.set(ghost.pid,ghost.start);position(ghost.node,ghost.start,ghostTargets.get(ghost.pid));ghost.node.style.opacity=String(1-eased);}
      for(const [id,edge] of newEdges){positionEdge(edge,positions);edge.style.opacity=String(oldEdges.has(id)?1:eased);}
      for(const edge of outgoing){positionEdge(edge,positions);edge.style.opacity=String(1-eased);}
      if(t<1){frame=requestAnimationFrame(paint);return;}
      for(const node of after.values()){node.removeAttribute('transform');node.style.opacity='';}
      for(const edge of newEdges.values())edge.style.opacity='';
      ghostNodes.forEach(ghost=>ghost.node.remove());outgoing.forEach(edge=>edge.remove());
      story.dataset.animating='false';frame=0;
    }
    paint(started);return true;
  }
  document.addEventListener('nids:household-update',event=>{
    const next=event.detail.nextStory;
    if(story?.isConnected && next?.dataset.personId===story.dataset.personId && update(next))event.preventDefault();
  });
  document.addEventListener('nids:navigation-start',event=>{
    if(!story?.isConnected)return;
    const url=new URL(event.detail.url,location.href);
    if(url.pathname===`/people/${story.dataset.personId}/households`){
      requestedWave=Number(url.searchParams.get('wave')||4);
      const status=story.querySelector('#household-changes p');
      if(status){if(loadingSummary===null)loadingSummary=status.textContent;status.textContent='Loading wave '+requestedWave+'…';}
    }
  });
  document.addEventListener('nids:navigation-error',()=>{
    if(!story?.isConnected)return;
    requestedWave=Number(story.dataset.wave);
    const status=story.querySelector('#household-changes p');if(status && loadingSummary!==null)status.textContent=loadingSummary;
    loadingSummary=null;
  });
  document.addEventListener('keydown',event=>{
    if(!story?.isConnected || !['ArrowLeft','ArrowRight'].includes(event.key) || event.altKey||event.ctrlKey||event.metaKey||event.shiftKey || event.target.closest('input,select,textarea,summary,[contenteditable="true"]'))return;
    const wave=(requestedWave||Number(story.dataset.wave))+(event.key==='ArrowRight'?1:-1);
    event.preventDefault();if(wave<1||wave>4)return;
    const link=[...story.querySelectorAll('[aria-label="Household snapshot wave"] a')].find(a=>Number(new URL(a.href).searchParams.get('wave'))===wave);
    if(!link)return;
    const target=new URL(link.href),remembered=choices.get(wave);
    if(remembered && [...story.querySelectorAll('.household-history-choice')].some(a=>{const url=new URL(a.href);return Number(url.searchParams.get('wave'))===wave && url.searchParams.get('hhid')===remembered;}))target.searchParams.set('hhid',remembered);
    const trigger=document.createElement('a');trigger.href=target.href;trigger.hidden=true;story.append(trigger);trigger.click();trigger.remove();
  });
  initialize();document.addEventListener('nids:navigate',initialize);
})();
