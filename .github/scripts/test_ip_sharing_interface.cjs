const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const {spawnSync}=require('node:child_process');
const {chromium}=require('playwright');
const root=path.resolve(__dirname,'../..');
const rendered=spawnSync(process.env.TEST_PYTHON||'python',[path.join(__dirname,'render_ip_sharing_fixtures.py')],{
  cwd:root,encoding:'utf8',env:{...process.env,TEST_MARIADB:'0'},maxBuffer:10*1024*1024,
});
assert.equal(rendered.status,0,rendered.stderr);
const fixtures=JSON.parse(rendered.stdout);

async function setup(width=1440,navigation='direct') {
  const browser=await chromium.launch({headless:true,...(process.env.PLAYWRIGHT_CHANNEL?{channel:process.env.PLAYWRIGHT_CHANNEL}:{})});
  const page=await browser.newPage({viewport:{width,height:1000}});
  const state={panel:'panel',requests:[],writes:[],errors:[]};
  page.on('pageerror',error=>state.errors.push(error.message));
  await page.addInitScript(()=>{document.startViewTransition=undefined;});
  await page.route('**/*',route=>{
    const request=route.request(),url=new URL(request.url());
    if(url.hostname!=='sharing.test')return route.abort();
    if(url.pathname.startsWith('/static/')) {
      const file=path.resolve(root,'hub_v2',url.pathname.slice(1));
      if(!file.startsWith(path.join(root,'hub_v2/static')+path.sep)||!fs.existsSync(file))return route.fulfill({status:404,body:''});
      return route.fulfill({body:fs.readFileSync(file),contentType:file.endsWith('.css')?'text/css':file.endsWith('.js')?'text/javascript':'application/octet-stream'});
    }
    if(url.pathname==='/start') {
      const body=fixtures.full.replace(/<section class="ip-share"[\s\S]*?<\/section>/,'<a href="/diplomacy/ip-sharing/">Abrir partilha</a>');
      return route.fulfill({contentType:'text/html',body});
    }
    if(url.pathname!=='/diplomacy/ip-sharing/')return route.fulfill({contentType:'application/json',body:'{}'});
    if(request.method()==='POST') {
      const values=Object.fromEntries(new URLSearchParams(request.postData()));
      state.requests.push(values);
      if(values.mode!=='sync') {state.writes.push(values);state.panel='queued';}
      return route.fulfill({contentType:'text/html',body:fixtures[state.panel]});
    }
    const body=url.searchParams.has('panel')?fixtures[state.panel]
      :request.headers()['hx-request']==='true'?fixtures.page_partial:fixtures.full;
    return route.fulfill({contentType:'text/html',body});
  });
  const firstSync=page.waitForResponse(response=>response.url().includes('/diplomacy/ip-sharing/')
    &&response.request().method()==='POST'&&new URLSearchParams(response.request().postData()).get('mode')==='sync');
  await page.goto('http://sharing.test'+(navigation==='direct'?'/diplomacy/ip-sharing/':'/start'));
  if(navigation==='htmx')await page.getByRole('link',{name:'Abrir partilha',exact:true}).click();
  await page.getByRole('heading',{name:'Partilha de IP',exact:true}).waitFor();
  await page.waitForFunction(()=>document.querySelector('#ip-share-metadata')&&document.querySelector('.ip-share')._x_dataStack);
  await firstSync;
  await page.waitForFunction(()=>!document.querySelector('.ip-share')._x_dataStack[0].requesting);
  return {browser,page,state};
}

test('automatic reads, quiet filters and mobile layout work without navigation or scroll jumps',async()=>{
  for(const width of [320,390,1440]) {
    const {browser,page,state}=await setup(width);
    try {
      await page.waitForFunction(()=>!document.querySelector('.ip-share')._x_dataStack[0].requesting);
      assert.ok(state.requests.some(r=>r.mode==='sync'),'opening the page checks review eligibility');
      const syncCount=state.requests.length;
      await page.evaluate(async()=>{const panel=document.querySelector('.ip-share')._x_dataStack[0];panel._lastSync=0;await panel.tick();});
      assert.equal(state.requests.length,syncCount,'polling only reads saved results, without requesting another game review');
      assert.equal(await page.getByRole('button',{name:'Verificar',exact:true}).count(),0);
      assert.equal(await page.getByText('IP compartilhado com',{exact:false}).count(),0);
      await page.evaluate(()=>{document.documentElement.style.scrollBehavior='auto';window.scrollTo(0,120);});
      const beforeRefresh=await page.evaluate(()=>scrollY);
      await page.evaluate(()=>document.querySelector('.ip-share')._x_dataStack[0].send('GET'));
      assert.ok(Math.abs(await page.evaluate(()=>scrollY)-beforeRefresh)<=1);
      await page.evaluate(()=>window.scrollTo(0,0));
      await page.getByRole('tab',{name:/Ativos/}).click();
      const incoming=page.locator('[data-share-row]').filter({hasText:'Nereu'});
      await incoming.waitFor({state:'hidden'});
      await page.getByRole('tab',{name:'Todos',exact:true}).click();
      const search=page.getByRole('searchbox',{name:'Buscar jogador'});
      await search.fill('Atlas');
      await incoming.waitFor({state:'hidden'});
      const y=await page.evaluate(()=>scrollY);
      await search.focus();
      await page.evaluate(()=>document.querySelector('.ip-share')._x_dataStack[0].send('GET'));
      assert.equal(await search.inputValue(),'Atlas');
      assert.equal(await search.evaluate(el=>el===document.activeElement),true);
      assert.ok(Math.abs(await page.evaluate(()=>scrollY)-y)<=1);
      assert.equal(await page.locator('body').evaluate(el=>el.scrollWidth>innerWidth+2),false);
      if(process.env.IP_SHARING_SCREENSHOT_DIR) {
        await search.fill('');
        fs.mkdirSync(process.env.IP_SHARING_SCREENSHOT_DIR,{recursive:true});
        await page.screenshot({path:path.join(process.env.IP_SHARING_SCREENSHOT_DIR,`sharing-${width}.png`),fullPage:true});
      }
      assert.deepEqual(state.errors,[]);
    }finally{await browser.close();}
  }
});

for(const navigation of ['direct','htmx']) {
test(`undo needs confirmation and reflects the actual completed state after ${navigation} navigation`,async()=>{
  const {browser,page,state}=await setup(1440,navigation);
  try {
    const row=page.locator('[data-share-row]').filter({hasText:'Atlas'}).filter({hasText:'Helios'});
    await row.getByRole('button',{name:/Ações do acordo/}).click();
    await row.getByRole('button',{name:'Desfazer acordo',exact:true}).click();
    const dialog=page.locator('[x-data="confirmDialog()"]');
    await dialog.waitFor({state:'visible'});
    assert.equal(state.writes.length,0);
    await dialog.getByRole('button',{name:'Cancelar',exact:true}).click();
    await dialog.waitFor({state:'hidden'});
    assert.equal(state.writes.length,0);
    await row.getByRole('button',{name:/Ações do acordo/}).click();
    await row.getByRole('button',{name:'Desfazer acordo',exact:true}).click();
    await dialog.getByRole('button',{name:'Desfazer acordo',exact:true}).click();
    await row.getByText('Desfazendo acordo…',{exact:true}).waitFor();
    assert.equal(state.writes.length,1);
    assert.equal(state.writes[0].mode,'cancel');
    assert.equal(state.writes[0].peer_id,'1001');
    state.panel='done';
    await page.evaluate(()=>document.querySelector('.ip-share')._x_dataStack[0].send('GET'));
    await row.waitFor({state:'detached'});
    await page.getByText('Acordo desfeito no jogo.',{exact:true}).waitFor();
    assert.equal(new URL(page.url()).pathname,'/diplomacy/ip-sharing/');
    assert.equal(new URL(page.url()).search,'');
    await page.reload();
    await page.getByRole('heading',{name:'Partilha de IP',exact:true}).waitFor();
    assert.deepEqual(state.errors,[]);
  }finally{await browser.close();}
});
}

test('a failed undo preserves the last real agreement and shows the failure',async()=>{
  const {browser,page,state}=await setup();
  try {
    const row=page.locator('[data-share-row]').filter({hasText:'Atlas'}).filter({hasText:'Helios'});
    await row.getByRole('button',{name:/Ações do acordo/}).click();
    await row.getByRole('button',{name:'Desfazer acordo',exact:true}).click();
    await page.locator('[x-data="confirmDialog()"] button').filter({hasText:'Desfazer acordo'}).click();
    await row.getByText('Desfazendo acordo…',{exact:true}).waitFor();
    state.panel='failed';
    await page.evaluate(()=>document.querySelector('.ip-share')._x_dataStack[0].send('GET'));
    await row.getByText('Acordo ativo',{exact:true}).waitFor();
    await row.getByText('A última ação não foi concluída. O estado anterior foi preservado.',{exact:true}).waitFor();
    assert.equal(state.writes.length,1);
  }finally{await browser.close();}
});

test('a background refresh preserves an open agreement menu',async()=>{
  const {browser,page,state}=await setup();
  try {
    const row=page.locator('[data-share-row]').filter({hasText:'Atlas'}).filter({hasText:'Helios'});
    await row.getByRole('button',{name:/Ações do acordo/}).click();
    await row.getByRole('button',{name:'Desfazer acordo',exact:true}).waitFor();
    const menu=await row.locator('.ip-share-menu').elementHandle();
    await page.evaluate(()=>document.querySelector('.ip-share')._x_dataStack[0].send('GET'));
    assert.equal(await menu.evaluate(el=>el.isConnected),true);
    assert.equal(await row.getByRole('button',{name:'Desfazer acordo',exact:true}).isVisible(),true);
    assert.equal(state.writes.length,0);
  }finally{await browser.close();}
});

for(const action of [{mode:'accept',players:'Nereu',button:'Aceitar',confirm:'Aceitar partilha',peer:'1003'},
                     {mode:'invite',players:'Cronos',button:'Propor acordo',confirm:'Propor partilha',peer:''}]) {
test(`${action.mode} uses the chosen pair and waits for confirmation`,async()=>{
  const {browser,page,state}=await setup();
  try {
    const row=page.locator('[data-share-row]').filter({hasText:action.players});
    await row.getByRole('button',{name:action.button,exact:true}).click();
    const dialog=page.locator('[x-data="confirmDialog()"]');
    await dialog.waitFor({state:'visible'});
    assert.equal(state.writes.length,0);
    const response=page.waitForResponse(r=>r.request().method()==='POST'
      &&new URLSearchParams(r.request().postData()).get('mode')===action.mode);
    await dialog.getByRole('button',{name:action.confirm,exact:true}).click();
    await response;
    assert.equal(state.writes.length,1);
    assert.equal(state.writes[0].mode,action.mode);
    assert.equal(state.writes[0].peer_id,action.peer);
    assert.deepEqual(state.errors,[]);
  }finally{await browser.close();}
});
}
