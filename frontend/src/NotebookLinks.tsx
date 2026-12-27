import {Fragment, useMemo, useState, type RefObject} from 'react';
import {Link2} from 'lucide-react';
import {getLanguage, tr} from './i18n';
import {label} from './NotebookLabels';
import type {Bookmark} from './types';
import './Notebook.css';

type OpenRow = (id:string,index:number)=>void;
export type LinkProps = {bookmarks?:Bookmark[]; openResult?:OpenRow};

const linkPattern = /\[\[#\^obs-([A-Za-z0-9-]{1,64})\|([\p{L}\p{N}_.· -]{1,100})\]\]/gu;
const title = (b:Bookmark)=>`${b.plugin.split('.').at(-1)?.replace(/[^\p{L}\p{N}_. -]/gu,'').slice(0,72)} · ${b.row_idx+1}`;
const source = (b:Bookmark)=>`${title(b)} · ${tr('Запуск')} ${b.run_id}`;

export function InsertLink({bookmarks,input,edit,disabled}:{
    bookmarks:Bookmark[]; input:RefObject<HTMLTextAreaElement|null>; edit:(text:string)=>void; disabled?:boolean;
}){
    const [full,setFull] = useState(false);
    const language=getLanguage();
    const options=useMemo(()=>bookmarks.map(b=>
        <option key={b.id} value={b.id}>{source(b)}</option>),[bookmarks,language]);
    if(!bookmarks.length) return null;
    function insert(id:string){
        const element=input.current,b=bookmarks.find(item=>item.id===id);
        if(!element || !b) return;
        const token=`[[#^obs-${b.id}|${title(b)}]]`;
        const start=element.selectionStart;
        const text=element.value.slice(0,start)+token+element.value.slice(element.selectionEnd);
        setFull(text.length>element.maxLength);
        if(text.length>element.maxLength) return;
        edit(text);
        element.focus();
        requestAnimationFrame(()=>element.setSelectionRange(start+token.length,start+token.length));
    }
    return <><label className="icon-button insert-finding" title={label('insert')}><Link2 size={16}/>
        <select aria-label={label('insert')} value="" disabled={disabled} onChange={event=>insert(event.target.value)}>
            <option value="" disabled>{label('insert')}</option>
            {options}
        </select>
    </label>{full && <small role="alert">{label('full')}</small>}</>;
}

export function LinkedNote({text,targets,openResult,linksOnly=false}:{
    text:string; targets:Map<string,Bookmark>; openResult:OpenRow; linksOnly?:boolean;
}){
    const parts=[];
    let start=0;
    for(const match of text.matchAll(linkPattern)){
        const b=targets.get(match[1]);
        if(!b) continue;
        parts.push(<Fragment key={match.index}>{!linksOnly && text.slice(start,match.index)}
            <button type="button" className="finding-link" title={source(b)}
                onClick={()=>openResult(b.run_id,b.row_idx)}><Link2 size={12}/>{title(b)}</button>
        </Fragment>);
        start=match.index+match[0].length;
    }
    if(linksOnly) return parts.length?<div className="finding-links">{parts}</div>:null;
    return <p className="bookmark-note">{parts}{text.slice(start)}</p>;
}
