import {test, expect} from '@playwright/test';
import {createServer} from 'vite';

test.use({channel: process.env.PLAYWRIGHT_CHANNEL ?? (process.platform === 'win32' ? 'msedge' : undefined)});
let server, origin;
test.beforeAll(async () => {
    server = await createServer({server: {host: '127.0.0.1', port: 0}, logLevel: 'error'});
    await server.listen();
    origin = server.resolvedUrls.local[0];
});
test.afterAll(async () => { await server?.close(); });

const created = '2026-01-01T12:00:00Z';
const cases = ['A','B'].map(id => ({
    id, name: id + '.raw', path: '/evidence/' + id, kind: 'demo', os: 'windows',
    size: 1024, sha256: null, hash_status: 'pending', created, notes: '',
}));
const run = {id:'run-a', case_id:'A', plugin:'windows.pslist.PsList', status:'completed',
    params:{}, columns:['Name'], created, started:created, finished:created, row_count:1};
const row = {index:0,depth:0,data:{Name:'needle'}};

test.beforeEach(async ({page}) => {
    await page.route('**/api/**', route => {
        const path = new URL(route.request().url()).pathname.slice(4);
        const payloads = {
            '/cases':cases, '/plugins':{plugins:[]}, '/health':{warnings:[]},
            '/preferences':{language:'ru',theme:'dark',last_case:'A',open_cases:['A','B'],hide_tip:true},
            '/workspace/pulse':{revision:1,busy:false},
            '/workspace/activity':{runs:[],active:[],total_runs:1,completed_runs:1},
            '/cases/A/runs':[run], '/cases/B/runs':[], '/cases/A/bookmarks':[], '/cases/B/bookmarks':[],
            '/cases/A/notebook':{text:'needle one, needle two',draft:null},
            '/cases/A/runs/run-a/rows/0/draft':{saved:{note:'',tags:'',color:'',pinned:false},draft:null},
            '/runs/run-a/rows':{rows:[row],total:1,columns:run.columns},
            '/runs/run-a/rows/0':row,
            '/cases/A/result-search':{matches:[{run_id:run.id,plugin:run.plugin,created,index:0,column:'Name',preview:'needle',context:''}],next_cursor:null},
        };
        if (!(path in payloads)) return route.fulfill({status:404,json:{detail:'Unknown test route ' + path}});
        return route.fulfill({json:payloads[path]});
    });
});

async function results(page) {
    await page.getByRole('navigation').getByRole('button',{name:/Результаты/}).click();
}

test('case search keeps the query and keyboard focus when the first run arrives', async ({page}) => {
    let releaseRuns;
    const runsReady = new Promise(resolve => { releaseRuns = resolve; });
    await page.route('**/api/cases/A/runs', async route => {
        await runsReady;
        await route.fulfill({json:[run]});
    });
    await page.goto(origin);
    await results(page);
    const trigger = page.getByRole('button',{name:'Поиск по результатам кейса'});
    await trigger.click();
    const input = page.getByRole('textbox',{name:'Поиск по результатам кейса'});
    await input.fill('needle');
    releaseRuns();

    await expect(page.getByRole('cell',{name:'needle'})).toBeVisible();
    await expect(input).toHaveValue('needle');
    await expect(input).toBeFocused();
    await expect(page.getByRole('button',{name:/Строка 1.*needle/})).toBeVisible();
    await input.press('Escape');
    await expect(trigger).toBeFocused();
});

test('a FileScan search hit shows one extraction control and one observation editor', async ({page}) => {
    const duplicateKeys = [];
    page.on('console', message => {
        if (message.text().includes('two children with the same key')) duplicateKeys.push(message.text());
    });
    const fileRun = {...run, plugin:'windows.filescan.FileScan'};
    const dump = {id:'windows.dumpfiles.DumpFiles', name:'DumpFiles', os:'windows',
        category:'files', description:'', version:'1', args:[]};
    await page.route('**/api/cases/A/runs', route => route.fulfill({json:[fileRun]}));
    await page.route('**/api/plugins', route => route.fulfill({json:{plugins:[dump]}}));
    await page.goto(origin);
    await results(page);
    await page.getByRole('button',{name:'Поиск по результатам кейса'}).click();
    await page.getByRole('textbox',{name:'Поиск по результатам кейса'}).fill('needle');
    await page.getByRole('button',{name:/Строка 1.*needle/}).click();
    const inspector = page.getByRole('dialog',{name:'Подробности строки'});
    await expect(inspector.getByRole('button',{name:'Закрыть инспектор'})).toBeFocused();
    await expect(inspector.getByRole('button',{name:'Открыть файл в DumpFiles'})).toHaveCount(1);
    await expect(inspector.getByRole('textbox')).toHaveCount(1);
    expect(duplicateKeys).toEqual([]);
});

test('observation drafts survive Escape, save and a second edit without auto-bookmarking', async ({page}) => {
    let saved={note:'',tags:'',color:'',pinned:false},draft=null;
    const writes=[];
    await page.route('**/api/cases/A/runs/run-a/rows/0/draft',async route=>{
        if(route.request().method()==='PUT')draft=route.request().postDataJSON();
        await route.fulfill({json:{saved,draft}});
    });
    await page.route('**/api/cases/A/bookmarks*',async route=>{
        if(route.request().method()==='POST'){
            const data=route.request().postDataJSON();
            writes.push(data);
            saved={...data,tags:data.tags.join(', ')};
            draft=null;
        }
        await route.fulfill({json:writes.map(b=>({...b,id:'abc',plugin:run.plugin,data:row.data}))});
    });
    await page.goto(origin);
    await results(page);
    const inspector=page.getByRole('dialog',{name:'Подробности строки'});
    const open=()=>page.getByRole('cell',{name:'needle'}).click();
    const note=inspector.getByRole('textbox',{name:'Заметка аналитика'});
    await open();
    await note.fill('pending');
    await note.press('Escape');
    await open();
    await expect(note).toHaveValue('pending');
    await expect(inspector.getByText('Черновик восстановлен')).toBeVisible();
    expect(writes).toEqual([]);
    await inspector.getByRole('button',{name:'Теги'}).click();
    await inspector.getByRole('textbox',{name:'Теги'}).fill('alpha, проверка');
    await inspector.getByRole('button',{name:'Синий'}).click();
    await inspector.getByRole('button',{name:'Закрепить наблюдение'}).click();
    await inspector.getByRole('button',{name:'Сохранить наблюдение'}).click();
    await expect.poll(()=>writes.length).toBe(1);
    expect(writes[0]).toMatchObject({note:'pending',tags:['alpha','проверка'],color:'blue',pinned:true});
    await note.fill('second draft');
    await inspector.getByRole('button',{name:'Закрыть инспектор'}).click();
    await open();
    await expect(note).toHaveValue('second draft');
    await inspector.getByRole('button',{name:'Сбросить черновик'}).click();
    await expect(note).toHaveValue('pending');
    await note.press('Escape');
    await page.getByRole('navigation').getByRole('button',{name:/Закладки/}).click();
    await expect(page.getByText('Закреплённые',{exact:true})).toBeVisible();
    await page.getByRole('button',{name:'#alpha'}).click();
    await expect(page.getByRole('textbox',{name:'Поиск по наблюдениям'})).toHaveValue('#alpha');
    const editor=page.getByRole('textbox',{name:'Текст расследования'});
    await expect(editor).toBeEnabled();
    await page.getByRole('combobox',{name:'Ссылка на наблюдение'}).selectOption('abc');
    await expect(editor).toHaveValue(/\[\[#\^obs-abc\|PsList · 1\]\]/);
    await page.getByRole('button',{name:'PsList · 1',exact:true}).click();
    await expect(note).toHaveValue('pending');
    expect(writes.length).toBe(1);
});

test('opening the active case again keeps its selected result available', async ({page}) => {
    await page.goto(origin);
    await results(page);
    await expect(page.getByRole('cell',{name:'needle'})).toBeVisible();
    await page.getByTitle('A.raw',{exact:true}).click();
    await expect(page.getByRole('cell',{name:'needle'})).toBeVisible();
});

test('returning to results keeps a dismissed search hit closed', async ({page}) => {
    await page.goto(origin);
    await results(page);
    await page.getByRole('button',{name:'Поиск по результатам кейса'}).click();
    await page.getByRole('textbox',{name:'Поиск по результатам кейса'}).fill('needle');
    await page.getByRole('button',{name:/Строка 1.*needle/}).click();
    await page.getByRole('button',{name:'Закрыть инспектор'}).click();
    await page.getByRole('navigation').getByRole('button',{name:'Обзор кейса'}).click();
    await results(page);
    await expect(page.getByRole('cell',{name:'needle'})).toBeVisible();
    await expect(page.getByRole('dialog',{name:'Подробности строки'})).toHaveCount(0);
});

test('a failed page of column values retries at the same offset', async ({page}) => {
    const offsets = [];
    await page.route('**/api/runs/run-a/values?**', route => {
        const offset = Number(new URL(route.request().url()).searchParams.get('offset'));
        const firstAttempt = !offsets.includes(offset);
        offsets.push(offset);
        if (offset === 100 && firstAttempt) return route.fulfill({status:503,json:{detail:'temporarily unavailable'}});
        const values = Array.from({length:offset ? 1 : 100}, (_,i) => ({
            token:'integer:' + (offset+i),type:'integer',value:offset+i,count:1,
        }));
        return route.fulfill({json:{values,has_more:offset===0,offset}});
    });
    await page.goto(origin);
    await results(page);
    await page.getByRole('button',{name:'Фильтр значений: Name'}).click();
    await page.getByRole('button',{name:'Загрузить ещё'}).click();
    await expect(page.getByRole('alert')).toContainText('temporarily unavailable');
    await page.getByRole('button',{name:/^(Повторить|Загрузить ещё)$/}).click();
    await expect(page.getByRole('checkbox')).toHaveCount(101);
    expect(offsets[0]).toBe(0);
    expect(offsets.slice(offsets.indexOf(100))).toEqual([100,100]);
});

test('repeating Enter in notebook find never rewrites the selected observation', async ({page}) => {
    await page.goto(origin);
    await page.getByRole('button',{name:'Блокнот расследования',exact:true}).click();
    const note = page.getByRole('textbox',{name:'Текст расследования'});
    await expect(note).toHaveValue('needle one, needle two');
    await page.getByRole('button',{name:'Поиск в блокноте'}).click();
    const find = page.getByRole('textbox',{name:'Поиск в блокноте'});
    await find.fill('needle');
    await page.keyboard.press('Enter');
    await page.keyboard.press('Enter');
    await expect(note).toHaveValue('needle one, needle two');
    await expect(page.getByText('2 / 2',{exact:true})).toBeVisible();
    await expect(find).toBeFocused();
    expect(await note.evaluate(element=>[element.selectionStart,element.selectionEnd])).toEqual([12,18]);
    await page.keyboard.press('Shift+Enter');
    await expect(page.getByText('1 / 2',{exact:true})).toBeVisible();
});
