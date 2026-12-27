import {useEffect, useRef, useState} from 'react';
import {ArrowUpRight, Search} from 'lucide-react';
import {api, time} from './api';
import {label} from './reviewLabels';
import {Dialog} from './Dialog';
import {tr} from './i18n';
import './CaseResultSearch.css';

type Match = {run_id:string; plugin:string; created:string; index:number; column:string; preview:string; context:string};
type Page = {scanned?:number;matches:Match[]; next_cursor:string|null};

export function CaseResultSearch({caseId, initialQuery, rememberQuery, close, openRow}: {
    caseId:string;
    initialQuery:string;
    rememberQuery:(query:string)=>void;
    close:()=>void;
    openRow:(runId:string, index:number)=>void;
}) {
    const [input, setInput] = useState(initialQuery);
    const [matches, setMatches] = useState<Match[]>([]);
    const [cursor, setCursor] = useState<string|null>(null);
    const [scanned,setScanned]=useState(0),[paused,setPaused]=useState(false);
    const [loading, setLoading] = useState(false);
    const [error, setError] = useState('');
    const query = input.trim();
    const request = useRef<AbortController|null>(null);
    const inputNode = useRef<HTMLInputElement>(null);
    useEffect(() => { inputNode.current?.focus(); }, []);

    async function scan(query:string, from:string|null) {
        const controller = new AbortController();
        request.current?.abort();
        request.current = controller;
        setPaused(false);setLoading(true);
        setError('');
        try {
            let page:Page;
            let position = from;
            // Do not show an empty page while there are still rows to scan.
            do {
                const args = new URLSearchParams({q:query, cursor:position??'',extended:'true'});
                page = await api<Page>(`/cases/${caseId}/result-search?${args}`,{signal:controller.signal});
                if(controller.signal.aborted)return;
                position = page.next_cursor;
                setCursor(position);
                setScanned(n=>n+(page.scanned??page.matches.length));
            } while (!page.matches.length && position && !controller.signal.aborted);
            if (controller.signal.aborted) return;
            setMatches(previous => from ? [...previous,...page.matches] : page.matches);
            setCursor(position);
        } catch (e) {
            if (!controller.signal.aborted) setError(e instanceof Error ? e.message : String(e));
        } finally {
            if (!controller.signal.aborted) setLoading(false);
        }
    }

    useEffect(() => {
        setScanned(0);setPaused(false);setMatches([]);
        setCursor(null);
        setError('');
        setLoading(Boolean(query));
        const timer = query ? window.setTimeout(() => void scan(query, null), 240) : undefined;
        return () => { window.clearTimeout(timer);request.current?.abort(); };
    },[caseId,query]);

    return <Dialog title={tr('Поиск по результатам кейса')} close={close} wide>
        <div className="case-result-search">
            <label className="search-input"><Search size={16}/><input ref={inputNode} maxLength={500}
                aria-label={tr('Поиск по результатам кейса')} placeholder={tr('PID, IP, путь или имя файла')}
                value={input} onChange={event=>{setInput(event.target.value);rememberQuery(event.target.value)}}/></label>
            <div className="case-search-matches">
                {matches.map((hit,index)=><div key={hit.run_id+':'+hit.index}>
                    {(index===0 || matches[index-1].run_id!==hit.run_id) &&
                        <h3>{hit.plugin.split('.').at(-1)} <small>{time(hit.created)} · {hit.run_id}</small></h3>}
                    <button className="case-search-hit" onClick={()=>openRow(hit.run_id,hit.index)}>
                        <span><small>{tr('Строка {0}',hit.index+1)} · {hit.column}{hit.context && ` · ${hit.context}`}</small><strong>{hit.preview}</strong></span>
                        <ArrowUpRight size={15}/>
                    </button>
                </div>)}
                {(loading||paused||scanned>0)&&<div className="case-search-progress">
                    <span role="status">{scanned?label('scanned')+' · '+scanned.toLocaleString():loading?tr('Ищем в сохранённых результатах…'):''}</span>
                    {loading&&request.current&&!request.current.signal.aborted&&<button className="text-button" onClick={()=>{request.current?.abort();setPaused(true);setLoading(false)}}>{label('stop')}</button>}
                    {paused&&<button className="text-button" onClick={()=>void scan(query,cursor)}>{label('resume')}</button>}
                </div>}
                {error && <div role="alert"><p>{tr(error)}</p><button className="text-button" onClick={()=>void scan(query,cursor)}>{tr('Повторить')}</button></div>}
                {!paused && !loading && !error && !matches.length &&
                    <p className="muted">{query ? tr('Ничего не найдено') : tr('Поиск по завершённым запускам текущего кейса.')}</p>}
                {!paused && cursor && !error && <button className="button secondary" disabled={loading} onClick={()=>void scan(query,cursor)}>{tr('Показать ещё')}</button>}
            </div>
        </div>
    </Dialog>;
}
