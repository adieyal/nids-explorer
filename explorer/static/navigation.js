(() => {
  let controller=null, generation=0, timer;
  const householdPages=new Map();
  let householdPath=null,householdGeneration=0;
  function pageKey(url){
    const key=new URL(url,location.href);key.hash='';
    if(key.searchParams.has('hhid')){
      const choices=[...document.querySelectorAll('[data-household-story] .household-history-choice')]
        .map(link=>new URL(link.href))
        .filter(choice=>choice.pathname===key.pathname && choice.searchParams.get('wave')===key.searchParams.get('wave'));
      if(choices.length===1 && choices[0].searchParams.get('hhid')===key.searchParams.get('hhid'))key.searchParams.delete('hhid');
    }
    key.searchParams.sort();return key.href;
  }
  async function preloadHouseholdWaves(){
    const story=document.querySelector('[data-household-story]');
    if(!story){householdPages.clear();householdPath=null;householdGeneration++;return;}
    if(householdPath!==location.pathname){householdPages.clear();householdPath=location.pathname;householdGeneration++;}
    const path=householdPath,version=householdGeneration;
    for(const link of story.querySelectorAll('[aria-label="Household snapshot wave"] a')){
      if(householdPath!==path || householdGeneration!==version || !story.isConnected)return;
      const key=pageKey(link.href);if(householdPages.has(key))continue;
      const pending=fetch(key,{credentials:'same-origin'}).then(async response=>{
        if(!response.ok)return null;
        await response.clone().text();return response;
      }).catch(()=>null);
      householdPages.set(key,pending);
      if(householdPages.size>8)householdPages.delete(householdPages.keys().next().value);
      await pending;
    }
  }
  document.body.classList.add('js-enhanced');
  const status=document.createElement('div');status.id='live-update-status';status.setAttribute('role','status');status.setAttribute('aria-live','polite');document.body.append(status);
  function cancel(){controller?.abort();generation++;document.body.removeAttribute('aria-busy');status.textContent='';status.className='';}
  function autoForm(form){return form.matches('.filter-panel form,.catalog-search,.source-section .inline-form,.sort-form,#cohort-people .inline-form,.baseline-panel form,.saved-scope form');}
  async function navigate(url,options={}){
    window.clearTimeout(timer);cancel();const token=generation;controller=new AbortController();
    document.dispatchEvent(new CustomEvent('nids:navigation-start',{detail:{url}}));
    const focus=document.activeElement;
    const focusName=focus instanceof HTMLInputElement || focus instanceof HTMLSelectElement ? focus.name : null;
    const selection=focus instanceof HTMLInputElement && ['text','search'].includes(focus.type)?focus.selectionStart:null;
    const scroll=window.scrollY;
    document.body.setAttribute('aria-busy','true');status.textContent='Updating…';status.className='';
    try{
      const targetPath=new URL(url,location.href).pathname;
      if(targetPath!==householdPath){householdPages.clear();householdPath=null;householdGeneration++;}
      const cached=!options.method && !options.fragment ? await householdPages.get(pageKey(url)) : null;
      if(token!==generation)return;
      const response=cached?.clone() || await fetch(url,{method:options.method||'GET',body:options.body,signal:controller.signal,credentials:'same-origin',headers:options.fragment?{'X-NIDS-Fragment':options.fragment}:{}});
      const html=await response.text();if(token!==generation)return;
      const parsed=new DOMParser().parseFromString(html,'text/html');
      if(!response.ok){
        status.textContent=parsed.querySelector('.error-page p:last-of-type')?.textContent || 'Could not update this selection.';status.className='update-error';
        document.dispatchEvent(new CustomEvent('nids:navigation-error',{detail:{url}}));return;
      }
      if(options.fragment){
        const section=parsed.querySelector('#'+options.fragment),current=document.getElementById(options.fragment);
        if(!section || !current)throw new Error('No table content');
        current.replaceWith(section);history.pushState({nids:true},'',url);window.scrollTo(0,scroll);status.textContent='';return;
      }
      const main=parsed.querySelector('#main');if(!main)throw new Error('No page content');
      const nextStory=parsed.querySelector('[data-household-story]');
      const familyUpdate=new CustomEvent('nids:household-update',{cancelable:true,detail:{nextStory}});
      const familyHandled=nextStory && !document.dispatchEvent(familyUpdate);
      if(!familyHandled)document.querySelector('#main').replaceWith(main);
      for(const selector of ['.site-header','.lookup-strip','.saved-scope']){const replacement=parsed.querySelector(selector);if(replacement)document.querySelector(selector)?.replaceWith(replacement);}
      document.title=parsed.title;
      const target=new URL(response.url||url,location.href);if(new URL(url,location.href).hash)target.hash=new URL(url,location.href).hash;
      if(!options.pop){history[options.automatic?'replaceState':'pushState']({nids:true},'',target);}
      document.dispatchEvent(new CustomEvent('nids:navigate',{detail:{familyHandled}}));
      void preloadHouseholdWaves();
      if(familyHandled){ /* The family renderer preserves chart position. */ }
      else if(options.automatic){
        if(focusName){const replacement=document.querySelector('[name="'+CSS.escape(focusName)+'"]:not([type="hidden"])');replacement?.focus({preventScroll:true});if(selection!==null && replacement instanceof HTMLInputElement)replacement.setSelectionRange(selection,selection);}
        window.scrollTo(0,scroll);
      }else if(target.hash){document.getElementById(decodeURIComponent(target.hash.slice(1)))?.scrollIntoView();}
      else window.scrollTo(0,0);
      status.textContent='';
    }catch(error){if(token===generation && error.name!=='AbortError'){status.textContent='Could not update. Your current selection is preserved; try again.';status.className='update-error';document.dispatchEvent(new CustomEvent('nids:navigation-error',{detail:{url}}));}}
    finally{if(token===generation)document.body.removeAttribute('aria-busy');}
  }
  function submit(form,automatic=false){
    if(!form.checkValidity())return;
    householdPages.clear();
    householdGeneration++;
    const method=(form.method||'get').toUpperCase();const data=new FormData(form);const url=new URL(form.action||location.href,location.href);
    if(method==='GET'){url.search=new URLSearchParams(data).toString();navigate(url.href,{automatic});}
    else navigate(url.href,{method,body:data,automatic});
  }
  document.addEventListener('click',event=>{
    const link=event.target.closest('a');if(!link || event.button!==0 || event.metaKey||event.ctrlKey||event.shiftKey||event.altKey || link.getAttribute('target') || link.hasAttribute('download'))return;
    const href=link.getAttribute('href') || link.getAttribute('xlink:href');if(!href)return;
    const url=new URL(href,location.href);if(url.origin!==location.origin || url.pathname.endsWith('.csv') || link.getAttribute('href')?.startsWith('#'))return;
    const fragment=link.closest('#cohort-people .pagination') && url.pathname===location.pathname && url.searchParams.get('page') ? 'cohort-people' : undefined;
    event.preventDefault();navigate(url.href,{fragment});
  });
  document.addEventListener('submit',event=>{const form=event.target;if(!(form instanceof HTMLFormElement))return;event.preventDefault();window.clearTimeout(timer);submit(form);});
  document.addEventListener('input',event=>{
    const input=event.target;if(!(input instanceof HTMLInputElement) || !input.form || !autoForm(input.form))return;
    cancel();window.clearTimeout(timer);timer=window.setTimeout(()=>submit(input.form,true),320);
  });
  document.addEventListener('change',event=>{
    const input=event.target;if(!(input instanceof HTMLInputElement || input instanceof HTMLSelectElement) || !input.isConnected || !input.form || !autoForm(input.form))return;
    if(input instanceof HTMLInputElement && !['checkbox','radio'].includes(input.type))return;
    cancel();window.clearTimeout(timer);submit(input.form,true);
  });
  window.addEventListener('popstate',()=>navigate(location.href,{pop:true}));
  void preloadHouseholdWaves();
})();
