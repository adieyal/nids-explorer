async (page) => {
  const browser=page.context().browser();
  if(!browser)throw new Error('Browser context unavailable');
  const context=await browser.newContext({viewport:{width:1440,height:1000}});
  const tab=await context.newPage();tab.setDefaultTimeout(10000);
  const base='http://127.0.0.1:3000',requests=[],errors=[];
  tab.on('request',request=>requests.push(request.url()));
  tab.on('pageerror',error=>errors.push(error.message));
  const assert=(condition,message)=>{if(!condition)throw new Error(message);};
  const ready=async()=>{
    await tab.waitForFunction(()=>document.querySelector('main')?.getAttribute('aria-busy')==='false');
    assert(await tab.locator('main [role=alert]').count()===0,'No protocol/hydration error should be shown');
  };
  try {
    const metadataResponse=tab.waitForResponse(response=>/\/api\/metadata\/[a-f0-9]+$/.test(response.url()));
    await tab.goto(base+'/people/720561?wave=3&module=adult');await ready();
    const metadata=await metadataResponse,metadataUrl=metadata.url(),headers=metadata.headers();
    assert(headers['cache-control'].includes('immutable'),'Metadata must be immutable at a content-versioned URL');
    assert(headers['content-encoding']==='gzip','First metadata response must use actual gzip transport');
    const valuesResponse=await tab.request.get(base+'/api/people/720561?wave=3&module=adult',{headers:{Accept:'application/json'}});
    const values=await valuesResponse.json();
    assert(values.data.fields.length>500,'Exercise a large source module');
    assert(values.data.fields.every(field=>Object.keys(field).sort().join(',')==='value,variable_id'),'Answers must contain only variable identity and raw value');
    assert(!values.meta&&!values.data.domains&&!values.data.current,'Repeated metadata and selected-record duplicates must be absent');
    // Independent golden digest of Dataset.fields(3,720561,Module.ADULT), ordered source-name/display/raw triples.
    const expectedCount=759, expectedDigest='9e5a6d7853e4ab16c6c3c85794c7d931df37acd005f3119c47d83d9cee691142';
    const rendered=await tab.locator('.source-section tbody tr').evaluateAll(async rows=>{const values=rows.map(row=>Array.from(row.querySelectorAll('td')).slice(0,3).map(cell=>cell.textContent));const digest=await crypto.subtle.digest('SHA-256',new TextEncoder().encode(JSON.stringify(values)));return {count:values.length,digest:Array.from(new Uint8Array(digest),byte=>byte.toString(16).padStart(2,'0')).join('')};});
    assert(rendered.count===expectedCount,'Every original source field must still render');
    assert(rendered.digest===expectedDigest,'Client lookup must preserve exact source names, display values and raw values');
    await tab.getByRole('navigation',{name:'Indicator domains'}).getByRole('link',{name:'Work',exact:true}).click();await tab.waitForURL(/domain=work/);await ready();
    await tab.getByRole('navigation',{name:'Main navigation'}).getByRole('link',{name:'Variable guide',exact:true}).click();await tab.waitForURL(/\/variables/);await ready();
    await tab.getByRole('combobox',{name:'Search names and definitions',exact:true}).fill('wage');await tab.waitForURL(/q=wage/);await ready();
    assert(requests.filter(url=>/\/api\/metadata\/[a-f0-9]+$/.test(url)).length===1,'Multiple answer/domain/dictionary/search requests must load metadata once');
    assert(requests.filter(url=>url.endsWith('/api/session')).length===1,'Unchanged mutable session revision should reuse one session request');
    const conditional=await tab.request.get(metadataUrl,{headers:{'If-None-Match':headers.etag,'Accept-Encoding':'identity'}});
    assert(conditional.status()===304&&(await conditional.body()).length===0,'Revalidation must return304 without metadata bytes');
    await tab.reload();await ready();
    const cached=await tab.evaluate(url=>{
      const resource=performance.getEntriesByName(url).find(entry=>entry.entryType==='resource');
      return resource?{transferSize:resource.transferSize,encodedBodySize:resource.encodedBodySize,decodedBodySize:resource.decodedBodySize}:null;
    },metadataUrl);
    assert(cached&&cached.transferSize===0,'Reload must reuse the browser metadata cache without downloading it again');
    assert(cached.decodedBodySize>cached.encodedBodySize,'Metadata transport must remain compressed');
    const idResponse=tab.waitForResponse(response=>response.url().includes('/api/lookup/suggestions?'));
    await tab.getByRole('combobox',{name:'Person or household ID',exact:true}).fill('72056');
    const ids=await (await idResponse).json();
    assert(ids.length&&ids.every(value=>!('label' in value)),'ID suggestions must not repeat the derived Person/Household label');
    await tab.waitForSelector('.lookup-options button');
    assert((await tab.locator('.lookup-options button').first().innerText()).includes('Person'),'ID labels must be reconstructed in the UI');
    const invalid=await tab.request.get(base+'/api/metadata/not-a-version',{headers:{Accept:'application/json'}});
    assert(invalid.status()===404&&invalid.headers()['cache-control']==='no-store','Invalid metadata versions must not be cached as immutable');
    assert(errors.length===0,errors.join('\n'));
    return {status:'PASS',checks:[`${expectedCount}-field Python display/raw parity`,'no inline definitions','one metadata/session load across views and searches','actual gzip','body-free304','browser-cache reuse after reload','compact ID suggestions','uncacheable invalid versions'],metadataBytes:cached,errors};
  } finally {await context.close();}
}
