import {useMemo, useState} from 'react';
import {ArrowRight, BookMarked, Download, Pin, Search, Trash2, X} from 'lucide-react';
import {api, post, short, value} from './api';
import {getLanguage, tr} from './i18n';
import {label} from './NotebookLabels';
import {NotebookEditor, investigationNotes} from './NotebookEditor';
import {LinkedNote} from './NotebookLinks';
import {PinButton} from './NotebookObservation';
import type {Bookmark, Case} from './types';

type Props = {
    active: Case;
    bookmarks: Bookmark[];
    openResult: (id:string,index?:number)=>void;
    reload: ()=>Promise<void>;
    failure: (error:unknown)=>void;
};

const chunk=40;

export function BookmarksView({active,bookmarks,openResult,reload,failure}:Props){
    const [{search,exactTag},setSearch]=useState({search:'',exactTag:false});
    const [limits,setLimits]=useState<Map<string,number>>(()=>new Map());
    function filter(text:string,exactTag=false){
        setSearch({search:text,exactTag});
        setLimits(new Map());
    }
    const [busy,setBusy]=useState('');
    const targets=useMemo(()=>new Map(bookmarks.map(b=>[b.id,b])),[bookmarks]);
    const query=search.trim().toLowerCase();
    const language=getLanguage();
    const {filtered,grouped}=useMemo(()=>{
        const tag=exactTag ? query.slice(1) : '';
        const filtered=!query ? bookmarks : bookmarks.filter(b=>tag
            ? b.tags.some(t=>t.toLowerCase()===tag)
            : [b.note,b.plugin,b.run_id,label(b.color),...b.tags.map(tag=>'#'+tag),...Object.values(b.data)]
                .some(item=>value(item).toLowerCase().includes(query)));
        const grouped=new Map<string,Bookmark[]>();
        for(const b of filtered){
            const key=b.pinned?'':b.plugin;
            if(!grouped.has(key)) grouped.set(key,[]);
            grouped.get(key)!.push(b);
        }
        return {filtered,grouped};
    },[bookmarks,query,language,exactTag]);

    async function change(b:Bookmark,remove=false){
        if(busy) return;
        setBusy(b.id);
        try{
            if(remove) await api(`/bookmarks/${b.id}`,{method:'DELETE'});
            else await post(`/cases/${active.id}/bookmarks`,{run_id:b.run_id,row_idx:b.row_idx,pinned:!b.pinned});
            await reload();
        }catch(error){failure(error)}
        finally{setBusy('')}
    }
    async function download(path:string){
        try{
            await investigationNotes.flush(active.id);
            const link=document.createElement('a');
            link.href=`/api/cases/${active.id}/${path}`;
            link.download='';
            link.click();
        }catch(error){failure(error)}
    }

    return <>
        <div className="page-heading"><div>
            <div className="eyebrow">{tr('Блокнот аналитика')}</div>
            <h1>{tr('Наблюдения и заметки')}<span>.</span></h1>
            <p>{tr('Сохранённые наблюдения, доказательства и ваши выводы в одном месте.')}</p>
        </div><div className="finding-exports">
            <button className="button secondary" onClick={()=>download('report.md')} title={label('markdown')} aria-label={label('markdown')}>
                <Download size={15}/>Markdown</button>
            <button className="button secondary" onClick={()=>download('report')}><Download size={15}/>{tr('Отчёт HTML')}</button>
        </div></div>
        <div className="notebook-layout"><section>
            <div className="section-heading"><h2>{tr('Наблюдения')}<span className="count-pill">{query?`${filtered.length} / ${bookmarks.length}`:bookmarks.length}</span></h2></div>
            {bookmarks.length>0 && <label className="search-input observation-search"><Search size={15}/>
                <input value={search} onChange={event=>filter(event.target.value)} aria-label={tr('Поиск по наблюдениям')} placeholder={tr('Поиск по наблюдениям')}/>
                {search && <button aria-label={tr('Сбросить фильтр')} onClick={()=>filter('')}><X size={14}/></button>}
            </label>}
            {filtered.length?Array.from(grouped,([plugin,group])=>{
                const limit=limits.get(plugin)??chunk;
                return <details open className="bookmark-group" key={plugin+':'+query}>
                <summary><strong>{plugin?plugin.split('.').at(-1):<><Pin size={13}/> {label('pinned')}</>}</strong>
                    <span className="count-pill">{group.length}</span></summary>
                <div className="bookmark-group-items">{group.slice(0,limit).map(b=><article className="bookmark-card" key={b.id} data-label={b.color}>
                    <div className="bookmark-heading">
                        <span className="bookmark-icon" title={label(b.color)}><BookMarked size={17}/></span>
                        <div><h3>{String(b.data.ImageFileName || b.data.Process || b.data.Owner || b.data.Variable || b.data.Name || b.plugin.split('.').at(-1))}</h3>
                            <span title={b.run_time}>{b.plugin} {tr('· строка')} {b.row_idx+1} · {b.run_id}</span></div>
                        <PinButton pinned={b.pinned} toggle={()=>void change(b)} disabled={!!busy}/>
                        <button className="icon-button" disabled={!!busy} title={tr('Удалить закладку')}
                            aria-label={tr('Удалить закладку')} onClick={()=>change(b,true)}><Trash2 size={15}/></button>
                    </div>
                    <div className="bookmark-values">{Object.entries(b.data).slice(0,5).map(([k,v])=><span key={k}>
                        <small>{k}</small><strong>{short(value(v),50)}</strong>
                    </span>)}</div>
                    {b.note && <LinkedNote text={b.note} targets={targets} openResult={openResult}/>}
                    {b.tags.length>0 && <div className="finding-tags-list">{b.tags.map(tag=>
                        <button key={tag} onClick={()=>filter('#'+tag,true)}>#{tag}</button>)}</div>}
                    <button className="text-button" onClick={()=>openResult(b.run_id,b.row_idx)}>
                        {tr('Открыть исходный результат')}<ArrowRight size={14}/></button>
                </article>)}
                {limit<group.length && <button className="text-button finding-more"
                    onClick={()=>setLimits(old=>new Map(old).set(plugin,limit+chunk))}>
                    {label('more')} · {limit} / {group.length}</button>}
                </div>
            </details>}):<section className="panel">{query?<p className="workspace-muted observation-empty">{tr('Ничего не найдено')}</p>:
                <div className="empty"><div className="empty-icon"><BookMarked size={28}/></div>
                    <h3>{tr('Сохраните первое наблюдение')}</h3>
                    <p>{tr('В результатах нажмите на строку или значок закладки. Сохранится ссылка на конкретный запуск и исходные данные.')}</p></div>}
            </section>}
        </section><aside className="panel case-notes">
            <NotebookEditor scope={active.id} title={tr('Заметки кейса')} bookmarks={bookmarks} openResult={openResult}/>
        </aside></div>
    </>;
}
