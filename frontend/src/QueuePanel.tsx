import {useEffect,useRef,useState} from 'react';
import {ChevronDown,ChevronUp,Loader2,RefreshCw,Square,X} from 'lucide-react';
import {ApiError,elapsed,post,time} from './api';
import {batchText as label} from './batchText';
import {Dialog} from './Dialog';
import {tr} from './i18n';
import {measuredProgress} from './workspaceState';
import type {OpenSaved,WorkspaceActivity,WorkspaceRun} from './WorkspaceViews';
import type {Run} from './types';
import './batch.css';

type Props={
    activity:WorkspaceActivity|null; close:()=>void; open:OpenSaved;
    reload:()=>Promise<void>; retry:(run:Run)=>Promise<void>;
};
type Cancellation={scope:'pending'|'all';ids:string[];description:string};
const name=(run:WorkspaceRun)=>run.plugin.split('.').at(-1)??run.plugin;

export function QueuePanel({activity,close,open,reload,retry}:Props){
    const [busy,setBusy]=useState(false), [error,setError]=useState('');
    const [confirm,setConfirm]=useState<Cancellation>();
    const active=activity?.active??[];
    const current=active.find(r=>r.status!=='queued');
    const pending=active.filter(r=>r.status==='queued');
    const failed=activity?.runs.filter(r=>r.status==='failed')??[];
    const progress=current?measuredProgress(current):null;
    const panel=useRef<HTMLElement>(null);
    useEffect(()=>{
        function escape(e:KeyboardEvent){
            if(e.key==='Escape'&&!confirm&&!e.defaultPrevented&&panel.current?.contains(document.activeElement)){
                e.preventDefault();e.stopPropagation();close();
            }
        }
        function outside(e:PointerEvent){
            if(confirm||!(e.target instanceof Element)||panel.current?.contains(e.target)||
                e.target.closest('.queue-link,.studio-dialog-backdrop'))return;
            close();
        }
        document.addEventListener('keydown',escape);
        document.addEventListener('pointerdown',outside);
        return ()=>{
            document.removeEventListener('keydown',escape);
            document.removeEventListener('pointerdown',outside);
        };
    },[close,confirm]);
    useEffect(()=>{
        const previous=document.activeElement;
        panel.current?.querySelector('button')?.focus();
        return ()=>{if(previous instanceof HTMLElement&&previous.isConnected&&
            (document.activeElement===document.body||panel.current?.contains(document.activeElement)))previous.focus()};
    },[]);
    async function perform(action:()=>Promise<unknown>){
        if(busy)return;
        setBusy(true);setError('');
        try{await action()}
        catch(e){setError(e instanceof ApiError&&e.status===409?label('changed'):e instanceof Error?tr(e.message):String(e))}
        finally{
            try{await reload()}catch(e){setError(e instanceof Error?tr(e.message):String(e))}
            setBusy(false);
        }
    }
    function move(index:number,direction:'up'|'down'){
        const neighbor=pending[index+(direction==='up'?-1:1)];
        if(!neighbor)return;
        void perform(()=>post('/queue/'+pending[index].id+'/move',{direction,neighbor_id:neighbor.id}));
    }
    function ask(scope:Cancellation['scope'],single?:WorkspaceRun){
        const items=single?[single]:scope==='all'?active:pending;
        const description=single?[tr('Отменить запуск'),name(single),single.case_name].join(' · ')+'?':
            label(scope==='all'?'allConfirm':'pendingConfirm',items.length);
        setConfirm({scope,description,ids:items.map(r=>r.id)});
    }
    function cancel(){
        if(!confirm)return;
        const {scope,ids}=confirm;
        setConfirm(undefined);
        void perform(async()=>{
            const result=await post<{cancelled:string[]}>('/queue/cancel',{scope,ids});
            if(result.cancelled.length<ids.length)setError(label('changed'));
        });
    }
    function jobLink(run:WorkspaceRun){
        return <button className="queue-run-link" title={run.plugin+' · '+run.case_name}
                       onClick={()=>{open(run.case_id,'results',run.id);close()}}>
            <strong>{name(run)}</strong><small>{run.case_name}</small>
        </button>
    }
    function stop(run:WorkspaceRun){
        return <button className="icon-button" disabled={busy} title={tr('Отменить запуск')}
                       aria-label={tr('Отменить запуск')+' · '+name(run)}
                       onClick={()=>ask(run.status==='queued'?'pending':'all',run)}><Square size={12}/></button>
    }
    return <><section ref={panel} id="analysis-queue" className="queue-popover batch-queue" aria-label={tr('Очередь анализа')}>
        <div className="panel-heading">
            <h3>{tr('Очередь анализа')}{active.length>0&&' · '+active.length}</h3>
            <button className="icon-button" title={tr('Скрыть очередь')} aria-label={tr('Скрыть очередь')} onClick={close}><X size={16}/></button>
        </div>
        {error&&<p className="batch-error" role="alert">{error}</p>}
        {!activity?<p className="muted"><Loader2 size={16} className="spin"/></p>:
            !active.length&&<p className="muted">{tr('Очередь пуста')}</p>}
        {current&&<div className="queue-now">
            <div className="queue-line">
                <Loader2 className="spin" size={14}/>{jobLink(current)}
                <small>{progress===null?elapsed(current):progress.toFixed(0)+'%'}</small>{stop(current)}
            </div>
            <div className="queue-details">
                <span>{tr(current.status==='indexing'?'Обработка':'Выполняется')}</span>
                {current.message&&<small title={tr(current.message)}>{tr(current.message)}</small>}
            </div>
            <div className={'progress-track '+(progress===null?'indeterminate':'')}>
                <i style={{width:(progress??35)+'%'}}/>
            </div>
        </div>}
        {pending.length>0&&<details className="queue-section" open>
            <summary>{tr('В очереди')} · {pending.length}</summary>
            {pending.map((r,index)=><div className="queue-line" key={r.id}>
                <small>{index+1}</small>{jobLink(r)}
                <button className="icon-button" title={label('up')} aria-label={label('up')+' · '+name(r)}
                        disabled={busy||!index} onClick={()=>move(index,'up')}><ChevronUp size={15}/></button>
                <button className="icon-button" title={label('down')} aria-label={label('down')+' · '+name(r)}
                        disabled={busy||index===pending.length-1} onClick={()=>move(index,'down')}><ChevronDown size={15}/></button>
                {stop(r)}
            </div>)}
        </details>}
        {failed.length>0&&<details className="queue-section">
            <summary>{label('failures')} · {failed.length}</summary>
            {failed.map(r=><div className="queue-line" key={r.id}>
                {jobLink(r)}<small>{time(r.created)}</small>
                <button className="icon-button" disabled={busy} title={tr('Повторить запуск')}
                        aria-label={tr('Повторить запуск')+' · '+name(r)} onClick={()=>perform(()=>retry(r))}>
                    <RefreshCw size={14}/>
                </button>
            </div>)}
        </details>}
        {active.length>0&&<div className="queue-actions">
            {pending.length>0&&<button className="text-button" disabled={busy} onClick={()=>ask('pending')}>{label('pending')}</button>}
            <button className="text-button" disabled={busy} onClick={()=>ask('all')}>{label('all')}</button>
        </div>}
    </section>
    {confirm&&<Dialog title={label('stop')} close={()=>setConfirm(undefined)}>
        <p className="batch-message">{confirm.description}</p>
        <div className="studio-dialog-footer">
            <button className="button secondary" onClick={()=>setConfirm(undefined)}>{label('back')}</button>
            <button className="button primary" onClick={cancel}>{label('stop')}</button>
        </div>
    </Dialog>}</>
}
