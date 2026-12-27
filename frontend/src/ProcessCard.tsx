import {useEffect,useRef,useState} from 'react';
import {ArrowUpRight,Bookmark,ChevronDown,Clock3,Loader2} from 'lucide-react';
import {api,time} from './api';
import {label} from './reviewLabels';
import {tr} from './i18n';
import './ProcessCard.css';

type Hit={index:number;preview:string;bookmarked:boolean;outside:boolean};
type Group={run:string;plugin:string;total:number;rows:Hit[];children:boolean;created:string};
type Findings={ambiguous:boolean;bookmarks:number;groups:Group[]};
type Open=(id:string,index:number)=>void;

function Sources({group,path,open}:{group:Group;path:string;open:Open}) {
    const [rows,setRows]=useState(group.rows);
    const [busy,setBusy]=useState(false),[error,setError]=useState(false);
    const controller=useRef<AbortController|null>(null);
    useEffect(()=>()=>controller.current?.abort(),[]);
    async function more(){
        if(busy)return;
        setError(false);setBusy(true);
        const request=controller.current=new AbortController();
        const q=new URLSearchParams({run_id:group.run,children:String(group.children),offset:String(rows.length)});
        try {
            const next=await api<Findings>(path+'?'+q,{signal:request.signal});
            if(!next.groups[0]?.rows.length)throw Error();
            setRows(old=>[...old,...next.groups[0].rows]);
        } catch { if(!request.signal.aborted)setError(true); }
        finally { if(!request.signal.aborted)setBusy(false); }
    }
    const name=group.plugin.split('.').at(-1);
    return <details className="pc-sources" open={group.total<=2&&!group.children}>
        <summary><span>{group.children?label('children')+' · ':''}{name}</span>
            <small title={group.run}>{time(group.created)}</small><b>{group.total}</b></summary>
        <div className="pc-rows">{rows.map(item=><button type="button" key={item.index} onClick={()=>open(group.run,item.index)}>
            <small>#{item.index+1}</small><span>{item.preview||name}{item.outside&&<em>{label('outside')}</em>}</span>
            {item.bookmarked&&<Bookmark size={13} fill="currentColor"/>}<ArrowUpRight size={13}/>
        </button>)}
        {rows.length<group.total&&<button type="button" disabled={busy} onClick={more}>{busy?<Loader2 size={12} className="spin"/>:error?tr('Повторить'):tr('Показать ещё')}</button>}</div>
    </details>;
}
export function ProcessCard({pid,caseId,open,timeline,revision}:{pid:number;caseId:string;open:Open;timeline:(pid:number)=>void;revision:string}){
    const [expanded,setExpanded]=useState(false);
    const [response,setResponse]=useState<Findings|null>(null),[failed,setFailed]=useState(false);
    const [attempt,setAttempt]=useState(0);
    const path='/cases/'+caseId+'/process/'+pid;
    useEffect(()=>{
        if(!expanded)return;
        const request=new AbortController();
        setFailed(false);setResponse(null);
        api<Findings>(path,{signal:request.signal}).then(result=>{if(!request.signal.aborted)setResponse(result)})
          .catch(()=>{if(!request.signal.aborted)setFailed(true)});
        return()=>request.abort();
    },[path,expanded,attempt,revision]);
    return <div className="process-card">
        <button type="button" className="pc-trigger" aria-expanded={expanded} onClick={()=>setExpanded(old=>!old)}>
            <span className="pid-pill">PID {pid}</span>{label('linked')}<ChevronDown size={14}/>
        </button>
        {expanded&&<section aria-label={label('linked')}>
            <button type="button" className="pc-time" onClick={()=>timeline(pid)}><Clock3 size={14}/>{label('timeline')}</button>
            {failed?<p role="alert">{label('fetch')} <button className="text-button" onClick={()=>setAttempt(n=>n+1)}>{tr('Повторить')}</button></p>
              :!response?<p role="status">{label('wait')}</p>:<>
                <p className={response.ambiguous?'pc-alert':''}>{label(response.ambiguous?'ambiguous':'via')}</p>
                {response.groups.length===0&&<p>{label('empty')}</p>}
                {response.groups.map(g=><Sources key={g.run+String(g.children)} group={g} path={path} open={open}/>)}
              </>}
        </section>}
    </div>;
}
