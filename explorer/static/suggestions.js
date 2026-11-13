(() => {
  function init(){
    for(const input of document.querySelectorAll('input[name="q"],input[name="field"]')){
      if(!(input instanceof HTMLInputElement) || input.dataset.suggestionsReady)continue;
      input.dataset.suggestionsReady='true';input.autocomplete='off';
      const list=document.createElement('datalist');list.id='suggest-'+input.name+'-'+Math.random().toString(36).slice(2);input.setAttribute('list',list.id);input.after(list);
      let controller=null,timer,token=0;
      function search(){
        token++;const current=token;controller?.abort();window.clearTimeout(timer);
        if(input.value.trim().length<2){list.replaceChildren();return;}
        timer=setTimeout(async()=>{
          controller=new AbortController();const form=new FormData(input.form);const params=new URLSearchParams({q:input.value.trim(),scope:input.name==='field'?'fields':'variables',wave:String(form.get('wave')||'4'),module:String(form.get('module')||'all'),catalog_wave:String(form.get('catalog_wave')||'all')});
          try{const response=await fetch('/search/suggestions?'+params,{signal:controller.signal});if(!response.ok)return;const results=await response.json();if(current!==token || !input.isConnected)return;
            list.replaceChildren(...results.map(result=>{const option=document.createElement('option');option.value=result.value;option.label=result.label;return option;}));
          }catch(error){if(error.name!=='AbortError')list.replaceChildren();}
        },120);
      }
      input.addEventListener('input',search);input.addEventListener('focus',search);
    }
  }
  init();document.addEventListener('nids:navigate',init);
})();
