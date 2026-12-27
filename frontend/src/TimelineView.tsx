import {useEffect, useState} from 'react';
import {ArrowLeft, ArrowUpRight, CalendarRange, Check, CheckCircle2, ChevronDown, Clock3,
    History, Layers, Loader2, RotateCcw, Search, X} from 'lucide-react';
import {api, time} from './api';
import {getLanguage, tr} from './i18n';
import {PageNavigation} from './PageNavigation';
import {Popover} from './Popover';
import {timelineLabels} from './timelineLabels';
import type {Case, Run} from './types';
import './TimelineView.css';

type Source = {plugin:string; run_id:string; run_created:string; row_idx:number; field:string; original:string};
type Event = Source & {time:string; data:Record<string,unknown>; sources?:Source[]};
type Interval = {start:string; end:string};
type Bin = Interval & {count:number};
type Page = {events:Event[]; total:number; offset:number; histogram:Bin[]};
type Selection = 'analysis'|'all'|'latest'|string[];
type OpenResult = (id:string, index?:number)=>void;
type Props = {active:Case; runs:Run[]; openResult:OpenResult; failure:(e:unknown)=>void; initialPid?:number};
const pageSize = 100;
const statuses:Record<string,string> = {
    queued:'В очереди', running:'Выполняется', indexing:'Обработка', completed:'Завершён', failed:'Ошибка',
    cancelled:'Отменён', interrupted:'Прерван',
};
const eventKey = (e:Source)=>JSON.stringify([e.run_id,e.row_idx,e.field]);
const stamp = (utc:string)=>utc.slice(0,19).replace('T',' ');
const fullStamp = (utc:string)=>utc.replace('T',' ').replace(/(\+00:00|Z)$/, '');
const runLabel = (plugin:string, created:string, id:string)=>
    `${plugin} · ${created.slice(0,10)} ${time(created)} · #${id.slice(0,8)}`;

function SourceFilter({value, runs, change}:{value:Selection; runs:Run[]; change:(selection:Selection)=>void}) {
    const [open,setOpen] = useState(false);
    const t = timelineLabels[getLanguage()];
    const options = {analysis:t.plugins, latest:tr('Последний завершённый запуск каждого плагина'), all:tr('Все завершённые запуски')};
    const selected = Array.isArray(value) ? value : [];
    const label = Array.isArray(value) ? t.selected + ' · ' + value.length : options[value];
    function toggle(id:string) {
        const updated = selected.includes(id) ? selected.filter(r=>r!==id) : [...selected,id];
        change(updated.length ? updated : 'analysis');
    }
    return <div className="dropdown-wrap timeline-source">
        <button className="timeline-control" aria-label={tr('Источники событий')} aria-expanded={open} title={label}
            onClick={()=>setOpen(!open)}><Layers size={14}/><span>{label}</span><ChevronDown size={14}/></button>
        {open && <Popover className="dropdown-menu timeline-source-options" label={tr('Источники событий')} dismiss={()=>setOpen(false)}>
            {(Object.keys(options) as (keyof typeof options)[]).map(id=><button key={id} aria-pressed={value===id}
                onClick={()=>{change(id);setOpen(false)}}><Check size={14}/>{options[id]}</button>)}
            {runs.length>0 && <div>{runs.map(r=><label key={r.id}>
                <input type="checkbox" checked={selected.includes(r.id)} onChange={()=>toggle(r.id)}/>
                <span>{r.plugin}{r.params.pid!=null && String(r.params.pid) ? ' · PID '+String(r.params.pid) : ''}
                    <small>{r.created.slice(0,10)} {time(r.created)} · #{r.id.slice(0,8)} · {r.row_count} {tr('строк')}</small></span>
            </label>)}</div>}
        </Popover>}
    </div>;
}

// The native picker edits UTC wall time. Never interpret these values in the workstation's local zone.
function toUTC(input:string, upper:boolean) {
    if (!input) return '';
    return input + (input.length===16 ? ':00' : '') + (upper ? '.999999Z' : 'Z');
}

function RangeFilter({range, change}:{range:Interval; change:(range:Interval)=>void}) {
    const t = timelineLabels[getLanguage()];
    const [open,setOpen] = useState(false);
    const [invalid,setInvalid] = useState(false);
    const title = range.start||range.end ? [range.start,range.end].map(d=>d ? fullStamp(d) : '…').join(' – ')+' UTC' : t.date+' · UTC';
    const close = ()=>{setOpen(false);setInvalid(false)};
    return <div className="dropdown-wrap timeline-range">
        <button className="timeline-control" title={title} aria-expanded={open} aria-label={t.date+' UTC'}
            onClick={()=>open ? close() : setOpen(true)}><CalendarRange size={14}/>{t.date} · UTC<ChevronDown size={14}/></button>
        {open && <Popover className="dropdown-menu timeline-range-options" label={t.date} dismiss={close}>
            <form onSubmit={event=>{
                event.preventDefault();
                const data = new FormData(event.currentTarget);
                const start = toUTC(String(data.get('start')), false);
                const end = toUTC(String(data.get('end')), true);
                if (start && end && start.slice(0,19)>end.slice(0,19)) {setInvalid(true);return}
                change({start,end});close();
            }}>
                {(['start','end'] as const).map(field=><label key={field}>{t[field]} · UTC
                    <input type="datetime-local" name={field} step="1" defaultValue={range[field].slice(0,19)}
                        min="0001-01-01T00:00:00" max="9999-12-31T23:59:59" onChange={()=>setInvalid(false)}/></label>)}
                {invalid && <p role="alert">{t.invalid}</p>}
                <div><button type="button" className="text-button" onClick={()=>{change({start:'',end:''});close()}}>{tr('Сбросить фильтр')}</button>
                    <button className="button secondary compact">{tr('Применить')}</button></div>
            </form>
        </Popover>}
    </div>;
}

function Histogram({bins, select}:{bins:Bin[]; select?:(range:Interval)=>void}) {
    const t = timelineLabels[getLanguage()];
    const peak = Math.max(...bins.map(bin=>bin.count));
    if (!bins.length || !peak) return null;
    const first = bins[0].start, last = bins[bins.length-1].end;
    const sameDay = first.slice(0,10)===last.slice(0,10);
    return <div className="timeline-chart" role="group" aria-label={t.activity}>
        <div><span>{t.activity} · UTC</span>
            <span>{stamp(first)}{first!==last && ' – '+stamp(last).slice(sameDay?11:0)}</span></div>
        <div className="timeline-bars">{bins.map(({start,end,count})=>{
            const title = fullStamp(start)+' – '+fullStamp(end)+' UTC · '+count+' '+tr('событий');
            return <button key={start} title={title} aria-label={title} disabled={!select || !count || bins.length===1}
                onClick={()=>select?.({start,end})}><i style={{height:count ? Math.max(9,100*count/peak)+'%' : '1px'}}/></button>;
        })}</div>
    </div>;
}

function ArtifactRow({event, openResult, nearby, highlight}:{
    event:Event; openResult:OpenResult; nearby:()=>void; highlight:boolean;
}) {
    const [expanded,setExpanded] = useState(false);
    const [shown,setShown] = useState(50);
    const t = timelineLabels[getLanguage()];
    const {data, sources=[]} = event;
    const pid = data.PID ?? data.Pid ?? data.pid ?? data.ProcessId ?? data['Process ID'];
    const process = data.ImageFileName || data.Process || data.Owner || data.Comm || data.COMM;
    const detail = data.ForeignAddr ? String(data.ForeignAddr)+' · '+String(data.ForeignPort ?? '') :
        data.Name || data.FileName || data.Path || data.Variable;
    const title = [process,detail].filter(Boolean).map(String).join(' · ') || event.plugin.split('.').at(-1);
    return <div className={'timeline-artifact'+(highlight?' highlighted':'')}>
        <div>
            <button className="timeline-row" title={event.original+' → '+event.time}
                onClick={()=>openResult(event.run_id,event.row_idx)}>
                <span className="timeline-time"><strong>{event.time.slice(11,23)}</strong><small>{event.time.slice(0,10)} UTC</small></span>
                <span className="timeline-node"><i/></span>
                <span className="timeline-detail"><strong>{title}{pid!=null && <span>PID {String(pid)}</span>}</strong>
                    <small>{event.field} · {event.plugin} · {tr('Строка {0}',event.row_idx+1)} · #{event.run_id.slice(0,8)}</small></span>
                <ArrowUpRight size={14}/>
            </button>
            {sources.length>1 && <button className="timeline-sources-toggle" aria-expanded={expanded}
                title={t.sources} aria-label={t.sources+' · '+sources.length} onClick={()=>setExpanded(!expanded)}>
                <Layers size={13}/>{sources.length}<ChevronDown size={12}/></button>}
            <button className="icon-button" title={t.context} aria-label={t.context} onClick={nearby}><History size={16}/></button>
        </div>
        {expanded && <div className="timeline-source-rows">{sources.slice(0,shown).map(source=>
            <button key={eventKey(source)} title={source.original} onClick={()=>openResult(source.run_id,source.row_idx)}>
                {runLabel(source.plugin,source.run_created,source.run_id)} · {source.field} · {tr('Строка {0}',source.row_idx+1)}
                <ArrowUpRight size={13}/>
            </button>)}
            {shown < sources.length && <button type="button" onClick={()=>setShown(n=>n+50)}>
                {tr('Показать ещё')}<span>{shown} / {sources.length}</span></button>}
        </div>}
    </div>;
}

function RunStatus({r}:{r:Run}) {
    return <span className={'status '+r.status}>
        {['running','indexing'].includes(r.status) ? <Loader2 size={12} className="spin"/> :
            r.status==='completed' ? <CheckCircle2 size={12}/> : <i/>}{tr(statuses[r.status] || r.status)}</span>;
}

function Empty({search, history=false}:{search:boolean; history?:boolean}) {
    const Icon = search ? Search : Clock3;
    return <div className="empty"><div className="empty-icon"><Icon size={28}/></div>
        <h3>{tr(search?'Совпадений нет':history?'История начинается с первого запуска':'Временных событий пока нет')}</h3>
        <p>{tr(search?'Измените запрос или сбросьте фильтр.':history?'Здесь появятся события выполнения плагинов.':
            'Запустите плагины с временными полями, например PsList, NetScan или DllList. События без часового пояса сюда не включаются.')}</p>
    </div>;
}

function shifted(utc:string, minutes:number) {
    const value = new Date(Date.parse(utc)+minutes*60000).toISOString();
    if (value.startsWith('+') || value.startsWith('-') || value.startsWith('0000-')) return '';
    return value.slice(0,19)+utc.slice(19);
}

export function TimelineView({active, runs, openResult, failure, initialPid}:Props) {
    const t = timelineLabels[getLanguage()];
    const [history,setHistory] = useState(false);
    const [q,setQ] = useState('');
    const [pid,setPid] = useState(initialPid?.toString() ?? '');
    const [sources,setSources] = useState<Selection>('analysis');
    const [range,setRange] = useState<Interval>({start:'',end:''});
    const [group,setGroup] = useState(true);
    const [page,setPage] = useState(0);
    const [around,setAround] = useState<{event:Event; minutes:number; previous:number}|null>(null);
    const [attempt,setAttempt] = useState(0);
    const [result,setResult] = useState<{key:string; data?:Page; error?:string}>();
    const completed = runs.filter(r=>r.status==='completed');
    const revision = JSON.stringify(completed.map(r=>[r.id,r.row_count]));
    const invalid = !around && !!pid && !/^[0-9]{1,10}$/.test(pid);
    const filtered = !!(q || pid || range.start || range.end || sources!=='analysis');
    const runEvents = history ? runs.slice().reverse().filter(r=>[r.plugin,r.status,r.created].some(v=>v.toLowerCase().includes(q.toLowerCase()))) : [];
    const scope = around ? (around.event.plugin==='studio.Pipeline' ? 'all' : 'analysis') : sources;
    const windowRange = around ? {start:shifted(around.event.time,-around.minutes),end:shifted(around.event.time,around.minutes)} : range;
    const params = new URLSearchParams({display:'true', histogram:'true', deduplicate:String(group),
        offset:String(page*pageSize), limit:String(pageSize), scope:Array.isArray(scope)?'all':scope});
    if (Array.isArray(scope)) scope.forEach(id=>params.append('run_id',id));
    if (windowRange.start) params.set('start',windowRange.start);
    if (windowRange.end) params.set('end',windowRange.end);
    if (!around && q) params.set('q',q);
    if (!around && pid) params.set('pid',pid);
    const url = '/cases/'+active.id+'/timeline?'+params;
    const key = JSON.stringify([url,revision,attempt]);

    useEffect(()=>{setPage(0)},[revision]);
    useEffect(()=>{
        if (history || invalid) return;
        const controller = new AbortController();
        const timer = window.setTimeout(()=>{
            api<Page>(url,{signal:controller.signal}).then(data=>{
                if (controller.signal.aborted) return;
                if (page && data.offset>=data.total) {
                    setPage(Math.max(0,Math.ceil(data.total/pageSize)-1));
                    return;
                }
                setResult({key,data});
            }).catch(error=>{
                if (!controller.signal.aborted) {
                    setResult({key,error:String(error instanceof Error ? error.message : error)});
                    failure(error);
                }
            });
        },!around && (pid || q) && !page ? 230 : 0);
        return ()=>{window.clearTimeout(timer);controller.abort()};
    },[key,url,history,invalid,failure,page]);
    const current = result?.key===key ? result : null;
    const data = current?.data;
    const error = current?.error;
    function reset() {
        setQ('');setPid('');setRange({start:'',end:''});setSources('analysis');setAround(null);setPage(0);
    }
    function chooseRange(next:Interval) {
        setPage(0);setRange(next);
    }
    function nearby(event:Event, minutes=5) {
        setAround({event,minutes,previous:around?.previous ?? page});setPage(0);
    }
    const showContext = !history && around;
    return <div className="case-timeline">
        <div className="page-heading"><div><h1>{tr('Временная шкала')}<span>.</span></h1>
            <p>{tr('Сопоставляйте временные поля артефактов с их источниками.')}</p></div>
            <span className="count-pill"><Clock3 size={15}/>{history ? runEvents.length : data?.total ?? '…'} {tr('событий')}</span>
        </div>
        <div className="timeline-toolbar">
            <div className="segmented">
                <button className={!history?'selected':''} aria-pressed={!history} onClick={()=>setHistory(false)}>{tr('Артефакты памяти')}</button>
                <button className={history?'selected':''} aria-pressed={history} onClick={()=>setHistory(true)}>{tr('Ход исследования')}</button>
            </div>
            {!showContext && <label className="search-input"><Search size={15}/>
                <input maxLength={512} placeholder={tr('Фильтр событий…')} aria-label={tr('Фильтр событий…')} value={q}
                    onChange={e=>{setQ(e.target.value);setPage(0)}}/>
                {q && <button title={tr('Сбросить фильтр')} aria-label={tr('Сбросить фильтр')}
                    onClick={()=>{setQ('');setPage(0)}}><X size={15}/></button>}</label>}
        </div>
        {!history && <div className="timeline-filters">
            {around ? <>
                <button className="text-button" onClick={()=>{setPage(around.previous);setAround(null)}}><ArrowLeft size={14}/>{t.back}</button>
                <span title={t.time}>{stamp(around.event.time)} UTC</span>
                <div className="segmented">{[1,5,15].map(m=>
                    <button className={m===around.minutes?'selected':''} key={m} aria-pressed={m===around.minutes}
                        onClick={()=>nearby(around.event,m)}>±{m} {t.minute}</button>)}</div>
            </> : <>
                <SourceFilter value={sources} runs={completed} change={value=>{setSources(value);setPage(0)}}/>
                <RangeFilter range={range} change={chooseRange}/>
                <label className="timeline-control timeline-pid">PID
                    <input type="text" inputMode="numeric" maxLength={10} value={pid} placeholder="—" aria-label={t.pid}
                        title={t.pid} aria-invalid={invalid} onChange={e=>{setPid(e.target.value);setPage(0)}}/>
                    {pid && <button title={tr('Сбросить фильтр')} aria-label={tr('Сбросить фильтр')}
                        onClick={()=>{setPid('');setPage(0)}}><X size={13}/></button>}
                </label>
                <label className="timeline-group"><input type="checkbox" checked={group}
                    onChange={e=>{setGroup(e.target.checked);setPage(0)}}/>{t.group}</label>
                {filtered && <button className="icon-button" title={tr('Сбросить фильтры')} aria-label={tr('Сбросить фильтры')}
                    onClick={reset}><RotateCcw size={15}/></button>}
                {(range.start || range.end) && <div className="timeline-active-range">
                    <button className="text-button" onClick={()=>chooseRange({start:'',end:''})}>
                        {range.start ? fullStamp(range.start) : '…'} – {range.end ? fullStamp(range.end) : '…'} UTC <X size={13}/>
                    </button></div>}
            </>}
        </div>}
        <section className="panel timeline-panel" aria-busy={!history && !current && !invalid}>
            {history ? runEvents.length ? runEvents.map(r=>
                <button className="timeline-row" key={r.id} onClick={()=>openResult(r.id)}>
                    <span className="timeline-time"><strong>{time(r.created).replace(' UTC','')}</strong><small>{r.created.slice(0,10)} UTC</small></span>
                    <span className="timeline-node"><i/></span>
                    <span className="timeline-detail"><strong>{r.plugin.split('.').at(-1)}</strong>
                        <small>{r.plugin} · {r.row_count} {tr('строк')}</small></span><RunStatus r={r}/>
                </button>) : <Empty history search={!!q}/> :
            invalid ? <div className="timeline-feedback" role="alert">{t.digits}</div> :
            error ? <div className="timeline-feedback"><p role="alert">{tr('Не удалось загрузить временную шкалу')} · {error}</p>
                <button className="button secondary" onClick={()=>setAttempt(n=>n+1)}>{tr('Повторить')}</button></div> :
            !data ? <div className="timeline-feedback" role="status"><Loader2 size={20} className="spin"/>
                <p>{tr('Загрузка временной шкалы…')}</p><small>{tr('При первом открытии индексируются временные поля сохранённых результатов.')}</small></div> :
            data.events.length ? <>
                <Histogram bins={data.histogram} select={around ? undefined : chooseRange}/>
                <div className="timeline-event-list" key={key}>{data.events.map(event=>
                    <ArtifactRow event={event} key={eventKey(event)} openResult={openResult} nearby={()=>nearby(event)}
                        highlight={!!around && (event.sources ?? [event]).some(s=>eventKey(s)===eventKey(around.event))}/>)}</div>
                <div className="table-pagination"><span>{tr('{0}–{1} из {2}',data.offset+1,data.offset+data.events.length,data.total)}</span>
                    <PageNavigation page={page} pages={Math.ceil(data.total/pageSize)} ready change={setPage}/></div>
            </> : <Empty search={filtered || !!around}/>}
        </section>
    </div>;
}
