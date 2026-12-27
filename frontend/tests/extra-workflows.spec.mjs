import {test, expect} from '@playwright/test';
import {createServer} from 'vite';

test.use({channel:process.env.PLAYWRIGHT_CHANNEL ?? (process.platform==='win32'?'msedge':undefined)});
let server, origin;
test.beforeAll(async()=>{
    server=await createServer({server:{host:'127.0.0.1',port:0},logLevel:'error'});
    await server.listen();
    origin=server.resolvedUrls.local[0];
});
test.afterAll(async()=>{await server?.close()});

const created='2026-01-01T12:00:00Z';
const image={id:'A',name:'A.raw',path:'sample',kind:'demo',os:'windows',size:1024,sha256:null,hash_status:'complete',created,notes:''};
const plugins=['PsList','PsTree','Memmap'].map(name=>({
    id:'windows.'+name.toLowerCase()+'.'+name,name,os:'windows',category:'processes',description:'',version:'1',
    args:[{name:'pid',type:'list_int',optional:true,description:''},...name==='Memmap'?[{name:'dump',type:'boolean',optional:true,description:''}]:[]]
}));
const jobs=plugins.map(({id},index)=>({id:'job-'+index,plugin:id,status:'queued',case_id:image.id,case_name:image.name,created,params:{},columns:[],row_count:0}));

async function open(page,{marks=[],active=[]}={}){
    const mutations=[];
    let profiles=[];
    await page.route('**/api/**',route=>{
        const req=route.request(),path=new URL(req.url()).pathname.slice(4);
        const body=req.postDataJSON();
        if(req.method()!=='GET') mutations.push({path,body});
        if(path==='/batch-profiles'&&req.method()==='POST'){
            profiles=[{...body,os:'windows',id:'profile-1'}];
            return route.fulfill({json:profiles[0]});
        }
        const payloads={
            '/cases':[image],'/plugins':{plugins},'/health':{warnings:[]},'/batch-profiles':profiles,
            '/preferences':{language:'en',theme:'dark',last_case:'A',open_cases:['A'],hide_tip:true},
            '/workspace/pulse':{revision:1,busy:!!active.length},
            '/workspace/activity':{runs:active,active,total_runs:active.length,completed_runs:0},
            '/cases/A/runs':active,'/cases/A/bookmarks':marks,'/cases/A/notebook':{text:'',draft:null},
            '/queue/cancel':{cancelled:body?.ids},'/queue/job-1/move':{ok:true},
            '/cases/A/runs/batch':jobs,
        };
        if(!(path in payloads))return route.fulfill({status:404,json:{detail:'Unknown '+path}});
        return route.fulfill({json:payloads[path]});
    });
    await page.goto(origin);
    await page.locator('.sidebar nav').waitFor();
    return mutations;
}

test('large groups render incrementally, exact tag chips and full-text queries find rows beyond the first group page',async({page})=>{
    const marks=Array.from({length:500},(_,i)=>({id:'b'+i,plugin:jobs[0].plugin,run_id:'job-0',row_idx:i,
        data:{Name:'artifact-'+i},tags:[i===0||i===499?'ioc':'ioc-extra'],note:'',color:'',pinned:false}));
    await open(page,{marks});
    await page.locator('.sidebar nav').getByRole('button',{name:/Bookmarks/}).click();
    const cards=page.locator('.bookmark-card');
    await expect(cards).toHaveCount(40);
    await page.locator('.finding-more').click();
    await expect(cards).toHaveCount(80);
    await cards.first().getByRole('button',{name:'#ioc',exact:true}).click();
    await expect(cards).toHaveCount(2);
    await expect(cards.last()).toContainText('artifact-499');
    await page.locator('.bookmark-group summary').click();
    await page.locator('.observation-search input').fill('artifact-432');
    await expect(cards).toHaveCount(1);
    await expect(cards.first()).toBeVisible();
    await page.locator('.insert-finding select').selectOption('b499');
    await expect(page.locator('.investigation-editor textarea')).toHaveValue(/\[\[#\^obs-b499\|PsList · 500\]\]/);
});

test('queue moves a neighbor, confirms cancellation and dismisses on navigation',async({page})=>{
    const writes=await open(page,{active:jobs});
    const queue=page.locator('#analysis-queue');
    await page.locator('.queue-link').click();
    await queue.getByRole('button',{name:'Move up · PsTree'}).click();
    await expect.poll(()=>writes.find(w=>w.path.endsWith('/move'))?.body).toEqual({direction:'up',neighbor_id:'job-0'});
    await queue.getByRole('button',{name:'Cancel pending'}).click();
    await page.keyboard.press('Escape');
    await expect(queue).toBeVisible();
    expect(writes.some(w=>w.path==='/queue/cancel')).toBe(false);
    await queue.getByRole('button',{name:'Cancel pending'}).click();
    await page.getByRole('dialog').getByRole('button',{name:'Confirm cancellation'}).click();
    await expect.poll(()=>writes.find(w=>w.path==='/queue/cancel')?.body).toEqual({scope:'pending',ids:jobs.map(j=>j.id)});
    await page.locator('.sidebar nav').getByRole('button',{name:/Plugins/}).click();
    await expect(queue).toBeHidden();
});

test('saved plugin profiles restore the selected order and PID before submitting',async({page})=>{
    const writes=await open(page);
    await page.locator('.sidebar nav').getByRole('button',{name:/Plugins/}).click();
    const menu=page.locator('.batch-dropdown > button');
    await menu.click();
    await page.getByRole('button',{name:/Quick Triage/}).click();
    await page.getByRole('button',{name:'Move up · PsTree'}).click();
    const first=page.locator('.batch-plugin').first();
    await first.locator('summary').click();
    await first.locator('.argument input').fill('4280');
    await page.getByPlaceholder('Profile name').fill('Process triage');
    await page.getByRole('button',{name:'Save profile'}).click();
    await expect(page.getByRole('button',{name:'Profile saved'})).toBeVisible();
    await page.keyboard.press('Escape');
    await menu.click();
    await page.locator('.batch-profile-row button').filter({hasText:'Process triage'}).click();
    await expect(first.locator('.argument input')).toHaveValue('4280');
    await page.locator('.studio-dialog-footer .primary').click();
    await expect.poll(()=>writes.find(w=>w.path.endsWith('/runs/batch'))?.body.runs).toEqual([
        {plugin:plugins[1].id,params:{pid:'4280'}},{plugin:plugins[0].id,params:{}}
    ]);
});

test('cancelling the global Memmap warning leaves the batch editor and its parameters intact',async({page})=>{
    const writes=await open(page);
    await page.locator('.sidebar nav').getByRole('button',{name:/Plugins/}).click();
    await page.getByRole('checkbox',{name:/Select plugin Memmap/}).click();
    await page.locator('.catalog-batch-toolbar .icon-button').click();
    const plugin=page.locator('.batch-plugin');
    await plugin.locator('summary').click();
    const dump=plugin.locator('input[type=checkbox]');
    await dump.check();
    await page.locator('.studio-dialog-footer .primary').click();
    const prompt=page.getByRole('dialog',{name:'Dump memory for all processes?'});
    await expect(prompt).toBeVisible();
    await page.keyboard.press('Escape');
    await expect(prompt).toBeHidden();
    await expect(dump).toBeChecked();
    expect(writes.some(w=>w.path.endsWith('/runs/batch'))).toBe(false);
    await plugin.locator('input:not([type=checkbox])').fill('4280');
    await page.locator('.studio-dialog-footer .primary').click();
    await expect.poll(()=>writes.find(w=>w.path.endsWith('/runs/batch'))?.body.runs).toEqual([
        {plugin:plugins[2].id,params:{dump:true,pid:'4280'}}
    ]);
});

test('quick notebook keeps the editor and status visible with search on a laptop screen',async({page})=>{
    await page.setViewportSize({width:1366,height:768});
    await open(page);
    await page.locator('.notebook-toggle').click();
    const panel=page.locator('.quick-notebook');
    await panel.locator('textarea').fill('Case A '.repeat(14000));
    await panel.locator('.notebook-editor-heading button[aria-expanded]').click();
    await panel.locator('.notebook-find input').fill('case');
    await page.keyboard.press('Shift+Enter');
    await expect(panel.locator('.notebook-find small')).toHaveText('14000 / 14000');
    const bounds=()=>panel.evaluate(el=>({
        overflow:el.scrollHeight-el.clientHeight,
        height:el.querySelector('textarea').clientHeight
    }));
    expect((await bounds()).overflow).toBeLessThanOrEqual(1);
    expect((await bounds()).height).toBeGreaterThanOrEqual(60);
    await page.keyboard.press('Escape');
    await expect(panel).toBeVisible();
    await page.locator('.queue-link').click();
    await expect(page.locator('#analysis-queue')).toBeVisible();
    await page.keyboard.press('Escape');
    await expect(page.locator('#analysis-queue')).toBeHidden();
    await expect(panel).toBeVisible();
});
