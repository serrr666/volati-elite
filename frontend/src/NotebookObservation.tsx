import {useEffect, useMemo, useRef, useState} from 'react';
import {Check, Pin, PinOff, Tags, X} from 'lucide-react';
import {tr} from './i18n';
import {label} from './NotebookLabels';
import {InsertLink} from './NotebookLinks';
import {observationDrafts, type Observation, type ObservationInput} from './observationDrafts';
import type {Bookmark, LabelColor} from './types';

const colors:LabelColor[]=['','red','amber','green','blue','violet'];
const parseTags=(text:string)=>Array.from(new Set(text.split(/[,，\s]+/u).map(tag=>tag.replace(/^#/,'')).filter(Boolean)));
const same=(a:Observation,b:Observation)=>a.note===b.note && a.tags===b.tags && a.pinned===b.pinned && a.color===b.color;

export function PinButton({pinned,toggle,disabled}:{pinned:boolean;toggle:()=>void;disabled?:boolean}){
    const text=label(pinned?'unpin':'pin');
    return <button type="button" className="icon-button finding-pin" aria-label={text} title={text}
        aria-pressed={pinned} disabled={disabled} onClick={toggle}>
        {pinned?<PinOff size={15}/>:<Pin size={15}/>}
    </button>;
}

// Keep typing local so changes do not redraw a page of result rows.
export function ObservationNote({caseId,runId,row,bookmarks,save,failure}:{
    caseId:string;runId:string;row:number;bookmarks:Bookmark[];
    save:(input:ObservationInput)=>Promise<void>;failure:(error:unknown)=>void;
}){
    const path=`/cases/${caseId}/runs/${runId}/rows/${row}/draft`;
    const [saved,setSaved]=useState<Observation>();
    const [data,setData]=useState<Observation>();
    const [attempt,setAttempt]=useState(0);
    const [status,setStatus]=useState<'loading'|'loadError'|'ready'|'pending'|'draft'|'restored'|'error'>('loading');
    const [tagsOpen,setTagsOpen]=useState(false);
    const input=useRef<HTMLTextAreaElement>(null);
    const latest=useRef<Observation>(undefined);
    const committing=useRef(false);
    const targets=useMemo(()=>bookmarks.filter(b=>b.run_id!==runId || b.row_idx!==row),[bookmarks,runId,row]);
    useEffect(()=>{
        let current=true;
        setStatus('loading');
        observationDrafts.load(path).then(({saved,draft})=>{
            if(!current) return;
            setSaved(saved);
            setData(latest.current=draft??saved);
            setStatus(draft?'restored':'ready');
        }).catch(()=>{if(current)setStatus('loadError')});
        return ()=>{
            current=false;
            void observationDrafts.flush(path).catch(failure);
        };
    },[path,attempt,failure]);

    if(!data || !saved) return <div className="finding-status">
        {status==='loadError'?<><span role="alert">{tr('Не удалось загрузить заметки')}</span>
            <button type="button" className="text-button" onClick={()=>setAttempt(n=>n+1)}>{tr('Повторить')}</button></>:tr('Загрузка…')}
    </div>;
    const dirty=!same(saved,data);
    const tags=parseTags(data.tags);
    const valid=tags.length<=32 && tags.every(tag=>Array.from(tag).length<=48 && /^[\p{L}\p{N}_-]+(?:\/[\p{L}\p{N}_-]+)*$/u.test(tag));
    function edit(changes:Partial<Observation>){
        const next={...latest.current!,...changes};
        setData(latest.current=next);
        setStatus('pending');
        observationDrafts.edit(path,next,ok=>setStatus(ok?'draft':'error'));
    }

    async function submit(){
        if(!data || committing.current) return;
        if(!valid){setTagsOpen(true);return}
        committing.current=true;
        const payload={...data,tags};
        try{
            await observationDrafts.commit(path,()=>save(payload));
            const canonical={...data,tags:tags.join(', ')};
            setSaved(canonical);
            if(latest.current===data){
                setData(latest.current=canonical);
                setStatus('ready');
            }
        }catch(error){
            failure(error);
            void observationDrafts.flush(path).catch(failure);
        }finally{committing.current=false}
    }

    return <form id="observation-editor" onSubmit={event=>{event.preventDefault();void submit()}}>
        <textarea ref={input} aria-label={tr('Заметка аналитика')} maxLength={20000} value={data.note}
            onChange={event=>edit({note:event.target.value})} placeholder={tr('Что стоит проверить? Почему эта строка важна?')} rows={4}/>
        <div className="finding-tools">
            <button type="button" className="finding-tags" onClick={()=>setTagsOpen(!tagsOpen)} aria-expanded={tagsOpen}>
                <Tags size={14}/>{label('tags')}{tags.length?` · ${tags.length}`:''}
            </button>
            <div className="finding-colors" role="group" aria-label={label('color')}>
                {colors.map(color=><button type="button" key={color} data-label={color} aria-pressed={data.color===color}
                    title={label(color)} aria-label={label(color)} onClick={()=>edit({color})}>
                    {!color?<X size={12}/>:color===data.color?<Check size={12}/>:null}
                </button>)}
            </div>
            <InsertLink input={input} bookmarks={targets} edit={note=>edit({note})}/>
            <PinButton pinned={data.pinned} toggle={()=>edit({pinned:!data.pinned})}/>
        </div>
        {tagsOpen && <input className="finding-tag-input" autoFocus aria-label={label('tags')} placeholder={label('hint')}
            value={data.tags} maxLength={2048} onChange={event=>edit({tags:event.target.value})}/>}
        {!valid && <small role="alert">{label('invalid')}</small>}
        {(dirty || status==='error' || status==='pending') && <div className="finding-status">
            <span role="status">{status==='error'?tr('Не удалось сохранить заметки'):status==='restored'?label('restored'):
                status==='pending'?tr('Сохраняем заметки…'):label('draft')}</span>
            {status==='error' && <button type="button" className="text-button" onClick={()=>edit(data)}>{tr('Повторить')}</button>}
            {dirty && <button type="button" className="text-button" onClick={()=>edit(saved)}>{label('discard')}</button>}
        </div>}
    </form>;
}
