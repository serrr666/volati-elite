import {useEffect,useState} from 'react';
import {ChevronDown,ChevronUp,Layers,Loader2,Play,Save,SlidersHorizontal,Trash2} from 'lucide-react';
import {api,ApiError} from './api';
import {Dialog} from './Dialog';
import {Popover} from './Popover';
import {tr} from './i18n';
import {compatibleWithCase, needsDumpWarning, presetRuns, type BatchProfile, type BatchRequest} from './batchProfiles';
import {batchText as label} from './batchText';
import type {Case,Plugin} from './types';
import './batch.css';

export type {BatchRequest} from './batchProfiles';

const warningText = () => tr('Без PID Volatility попытается сохранить дамп каждого процесса. Проверьте свободное место.');

export function useDumpConfirmation(){
    const [answer,setAnswer]=useState<((ok:boolean)=>void)|null>(null);
    const confirmDump=()=>new Promise<boolean>(resolve=>setAnswer(()=>resolve));
    function finish(ok:boolean){setAnswer(null);answer?.(ok)}
    const dumpDialog=answer&&<Dialog title={label('dump')} close={()=>finish(false)}>
        <p className="batch-message">{warningText()}</p>
        <div className="studio-dialog-footer">
            <button className="button secondary" onClick={()=>finish(false)}>{tr('Отмена')}</button>
            <button className="button primary" onClick={()=>finish(true)}>{label('dumpAction')}</button>
        </div>
    </Dialog>;
    return {confirmDump,dumpDialog};
}

export function PluginArgument({argument:a,params,setParams}:{argument:Plugin['args'][number];params:Record<string,unknown>;setParams:(v:Record<string,unknown>)=>void}){
    return <label className={'argument '+(a.type==='boolean'?'boolean':'')}><span><code>--{a.name}</code>{!a.optional&&<em>{tr('Обязательно')}</em>}</span>{a.type==='boolean'?<input type="checkbox" checked={Boolean(params[a.name]??a.default??false)} onChange={e=>setParams({...params,[a.name]:e.target.checked})}/>:a.type==='choice'?<select value={String(params[a.name]??'')} onChange={e=>setParams({...params,[a.name]:e.target.value})}><option value="">{tr('По умолчанию')}</option>{a.choices.map(c=><option key={c}>{c}</option>)}</select>:<input value={String(params[a.name]??'')} placeholder={a.default!=null?String(a.default):a.type.startsWith('list')?tr('Значения через пробел'):tr('Введите значение')} onChange={e=>setParams({...params,[a.name]:e.target.value})}/>}<small>{a.description}</small></label>;
}

type BatchProps = {
    plugins:Plugin[]; active?:Case; os:string; visible:Plugin[];
    selected:BatchRequest[]; setSelected:(runs:BatchRequest[])=>void;
    busy:boolean; setBusy:(busy:boolean)=>void;
    queue:(runs:BatchRequest[])=>Promise<boolean>;
};

const endpoint='/batch-profiles';
const errorText=(error:unknown)=>error instanceof Error?tr(error.message):String(error);

export function PluginBatch({plugins,active,os,visible,selected,setSelected,busy,setBusy,queue}:BatchProps){
    const [profiles,setProfiles]=useState<BatchProfile[]>([]);
    const [menu,setMenu]=useState(false), [editing,setEditing]=useState(false);
    const [profile,setProfile]=useState<BatchProfile>(), [remove,setRemove]=useState<BatchProfile>();
    const [error,setError]=useState('');
    const byId=new Map(plugins.map(p=>[p.id,p]));
    const selectedIds=new Set(selected.map(r=>r.plugin));
    const extra=visible.filter(p=>compatibleWithCase(p,active)&&!selectedIds.has(p.id));
    const valid=(runs:BatchRequest[])=>runs.length>0&&runs.every(run=>{
        const plugin=byId.get(run.plugin);
        return plugin&&compatibleWithCase(plugin,active);
    });
    useEffect(()=>{
        if(!menu)return;
        let cancelled=false;
        setError('');
        api<BatchProfile[]>(endpoint).then(list=>{if(!cancelled)setProfiles(list)})
            .catch(e=>{if(!cancelled)setError(errorText(e))});
        return ()=>{cancelled=true};
    },[menu]);
    useEffect(()=>{if(!selected.length)setProfile(undefined)},[selected.length]);
    function choose(runs:BatchRequest[],source?:BatchProfile){
        setSelected(runs);setProfile(source);setMenu(false);setEditing(true);
    }
    function saved(value:BatchProfile){
        setProfile(value);setSelected(value.runs);
        setProfiles(old=>[...old.filter(p=>p.id!==value.id),value]);
    }
    async function erase(value:BatchProfile){
        setBusy(true);
        try{
            await api(endpoint+'/'+value.id,{method:'DELETE'});
            setProfiles(old=>old.filter(p=>p.id!==value.id));
            if(profile?.id===value.id){setProfile(undefined);setSelected([])}
            setRemove(undefined);
        }catch(e){setError(errorText(e))}finally{setBusy(false)}
    }
    async function run(runs:BatchRequest[]){
        setBusy(true);
        try{if(await queue(runs)){setSelected([]);setEditing(false)}}
        finally{setBusy(false)}
    }
    function submit(){
        if(profile||selected.some(r=>Object.keys(r.params).length||byId.get(r.plugin)?.args.some(a=>!a.optional&&a.default==null))){
            setEditing(true);
        }else void run(selected);
    }
    return <><div className="catalog-batch-toolbar">
        <div className="dropdown-wrap batch-dropdown">
            <button type="button" className="text-button" disabled={busy} aria-haspopup="dialog" aria-expanded={menu}
                    title={label('profiles')} onClick={()=>setMenu(!menu)}>
                <Layers size={15}/><span>{profile?.name||label('profiles')}</span><ChevronDown size={13}/>
            </button>
            {menu&&<Popover className="dropdown-menu batch-profiles" label={label('profiles')} dismiss={()=>setMenu(false)}>
                {(['triage','process','files'] as const).map(key=>{
                    const runs=presetRuns(key,plugins,os,active);
                    return <div key={key} className="batch-profile-row">
                        <button disabled={!runs.length} onClick={()=>choose(runs)}
                                title={runs.length?runs.map(r=>r.plugin).join('\n'):label('unavailable')}>
                            <span>{label(key)}</span><small>{runs.length||'—'}</small>
                        </button>
                    </div>;
                })}
                {profiles.length>0&&<small>{label('saved')}</small>}
                {profiles.map(item=>{
                    const available=valid(item.runs);
                    return <div key={item.id} className="batch-profile-row">
                        <button disabled={!available} title={available?item.runs.map(r=>r.plugin).join('\n'):label('unavailable')}
                                onClick={()=>choose(item.runs,item)}>
                            <span>{item.name}</span><small>{item.os} · {item.runs.length}</small>
                        </button>
                        <button className="icon-button" title={label('remove')} aria-label={label('remove')+' · '+item.name}
                                onClick={()=>{setRemove(item);setMenu(false);setError('')}}><Trash2 size={14}/></button>
                    </div>
                })}
                {error&&<p role="alert">{error}</p>}
            </Popover>}
        </div>
        <span>{tr('Выбрано: {0}',selected.length)}</span>
        <button className="text-button" title={tr('Не более 50 плагинов за один запуск')}
                disabled={busy||!extra.length||selected.length+extra.length>50}
                onClick={()=>setSelected([...selected,...extra.map(p=>({plugin:p.id,params:{}}))])}>{tr('Выбрать видимые')}</button>
        <button className="text-button" disabled={!selected.length||busy} onClick={()=>setSelected([])}>{tr('Снять выделение')}</button>
        <button className="icon-button" title={tr('Параметры выбранных плагинов')} aria-label={tr('Параметры выбранных плагинов')}
                disabled={!valid(selected)||busy} onClick={()=>setEditing(true)}><SlidersHorizontal size={16}/></button>
        <button className="button primary compact" disabled={!valid(selected)||!active||busy}
                title={!active?tr('Сначала откройте образ памяти'):undefined} onClick={submit}>
            {busy?<Loader2 size={15} className="spin"/>:<Play size={15}/>} {tr('Запустить выбранные ({0})',selected.length)}
        </button>
    </div>
    {editing&&valid(selected)&&<BatchEditor selected={selected} byId={byId} profile={profile} saved={saved} run={run}
        canRun={!!active} busy={busy} close={()=>setEditing(false)}/>}
    {remove&&<Dialog title={label('remove')} close={()=>!busy&&setRemove(undefined)}>
        <p className="batch-message">{label('removeQuestion',remove.name)}</p>
        {error&&<p role="alert" className="batch-message">{error}</p>}
        <div className="studio-dialog-footer">
            <button className="button secondary" disabled={busy} onClick={()=>setRemove(undefined)}>{tr('Отмена')}</button>
            <button className="button primary" disabled={busy} onClick={()=>erase(remove)}>{label('remove')}</button>
        </div>
    </Dialog>}</>;
}

type EditorProps = {
    selected:BatchRequest[]; byId:Map<string,Plugin>; profile?:BatchProfile;
    saved:(profile:BatchProfile)=>void; run:(runs:BatchRequest[])=>Promise<void>;
    canRun:boolean; busy:boolean; close:()=>void;
};

function BatchEditor({selected,byId,profile,saved,run,canRun,busy,close}:EditorProps){
    const [runs,setRuns]=useState(selected), [name,setName]=useState(profile?.name??'');
    const [saving,setSaving]=useState(false), [error,setError]=useState(''), [didSave,setDidSave]=useState(false);
    const loading=busy||saving;
    const mixed=new Set(runs.map(r=>byId.get(r.plugin)!.os).filter(os=>os!=='generic')).size>1;
    const missing=runs.some(r=>byId.get(r.plugin)!.args.some(a=>!a.optional&&a.default==null&&
        !String(r.params[a.name]??'').trim()));
    const warning=runs.some(r=>needsDumpWarning(r.plugin,r.params));
    function change(next:BatchRequest[]){
        setRuns(next);setDidSave(false);setError('');
    }
    function move(index:number,offset:number){
        const next=[...runs];
        next.splice(index+offset,0,next.splice(index,1)[0]);
        change(next);
    }
    async function save(){
        setSaving(true);setError('');
        try{
            const value=await api<BatchProfile>(endpoint+(profile?'/'+profile.id:''),{
                method:profile?'PUT':'POST',body:JSON.stringify({name:name.trim(),runs}),
            });
            saved(value);setName(value.name);setDidSave(true);
        }catch(e){setError(e instanceof ApiError&&e.status===409?label('duplicate'):errorText(e))}
        finally{setSaving(false)}
    }
    return <Dialog title={tr('Параметры выбранных плагинов')} close={()=>!loading&&close()}>
        <div className="batch-dialog-body">
            <p className="muted">{tr('Запуски выполнятся по очереди. Все результаты сохранятся отдельно.')}</p>
            <div className="batch-save-row">
                <input aria-label={label('name')} placeholder={label('name')} value={name} maxLength={80}
                       disabled={loading} onChange={e=>{setName(e.target.value);setDidSave(false);setError('')}}/>
                <button className="button secondary compact" disabled={loading||missing||mixed||!name.trim()||didSave} onClick={save}>
                    {saving?<Loader2 size={14} className="spin"/>:<Save size={14}/>}
                    {label(didSave?'savedOk':'save')}
                </button>
            </div>
            {mixed&&<p className="muted">{label('mixed')}</p>}
            {error&&<p className="batch-error" role="alert">{error}</p>}
            <fieldset disabled={loading} className="batch-args">
                {runs.map(({plugin,params},index)=>{
                    const p=byId.get(plugin)!;
                    return <div key={plugin} className="batch-plugin">
                        {runs.length>1&&<div className="batch-move">
                            <button className="icon-button" disabled={!index} aria-label={label('up')+' · '+p.name}
                                    title={label('up')} onClick={()=>move(index,-1)}><ChevronUp size={15}/></button>
                            <button className="icon-button" disabled={index===runs.length-1} aria-label={label('down')+' · '+p.name}
                                    title={label('down')} onClick={()=>move(index,1)}><ChevronDown size={15}/></button>
                        </div>}
                        <details open={p.args.some(a=>!a.optional&&a.default==null)||Object.keys(selected.find(r=>r.plugin===plugin)?.params??{}).length>0||undefined}>
                            <summary title={plugin}>{p.name}<small>{p.os}</small></summary>
                            {p.args.map(a=><PluginArgument key={a.name} argument={a} params={params}
                                setParams={values=>change(runs.map(r=>r.plugin===plugin?{plugin,params:values}:r))}/>)}
                            {!p.args.length&&<p className="muted">{tr('Дополнительные параметры не требуются.')}</p>}
                        </details>
                    </div>;
                })}
            </fieldset>
        </div>
        {warning&&<p className="batch-message batch-warning" role="alert">{warningText()}</p>}
        <div className="studio-dialog-footer">
            <button className="button secondary" onClick={close} disabled={loading}>{tr('Закрыть')}</button>
            <button className="button primary" disabled={loading||missing||!canRun} onClick={()=>run(runs)}>
                {busy?<Loader2 size={15} className="spin"/>:<Play size={15}/>} {tr('Запустить выбранные ({0})',runs.length)}
            </button>
        </div>
    </Dialog>;
}
