import {useEffect, useRef, useState} from 'react';
import {ArrowUpRight, Copy, Download, FileText} from 'lucide-react';
import {api, ApiError, bytes} from './api';
import {tr} from './i18n';
import {PageNavigation} from './PageNavigation';

export type ExtractedFile = {name: string; size: number | null; available?: boolean};
type Digests = {md5: string; sha256: string};
type HashState = Digests | 'failed' | 'unavailable';
type Preview = {signature:string|null; hex:string; bytes_read:number};

function hexdump(hex:string) {
    if (!hex) return '';
    const bytes=hex.split(' ');
    const lines=[];
    for (let offset=0;offset<bytes.length;offset+=16) {
        lines.push(offset.toString(16).padStart(4,'0')+'  '+bytes.slice(offset,offset+16).join(' '));
    }
    return lines.join('\n');
}

function BinaryPreview({runId, name}: {runId:string; name:string}) {
    const [expanded, setExpanded] = useState(false);
    const [data, setData] = useState<Preview|null>(null);
    const [error,setError] = useState('');
    useEffect(() => {
        if (!expanded) return;
        const request = new AbortController();
        setData(null);
        setError('');
        api<Preview>(`/runs/${runId}/artifact-preview?name=${encodeURIComponent(name)}`,{signal:request.signal})
            .then(value=>{if (!request.signal.aborted) setData(value)})
            .catch(e=>{if (!request.signal.aborted) setError(e instanceof Error ? e.message : String(e))});
        return ()=>request.abort();
    },[runId,name,expanded]);
    return <div className="artifact-preview">
        <button className="text-button" aria-expanded={expanded} onClick={()=>setExpanded(value=>!value)}>{tr('Первые байты файла')}</button>
        {expanded && (data ? <><p>{tr('Сигнатура')} · {data.signature??tr('Не распознана')} · {tr('Байт: {0}',data.bytes_read)}</p><pre>{hexdump(data.hex)}</pre></>
            : <p role={error ? 'alert' : 'status'}>{error || tr('Загружаем извлечённые файлы…')}</p>)}
    </div>;
}

export function RunArtifacts({runId, files, notify, failure}: {
    runId: string;
    files: ExtractedFile[];
    notify: (message: string) => void;
    failure: (error: unknown) => void;
}) {
    const [requestedPage, setPage] = useState(0);
    const [attempt, setAttempt] = useState(0);
    const [results, setResults] = useState(new Map<string, HashState>());
    const pageSize = 30;
    const pages = Math.ceil(files.length / pageSize);
    const page = Math.min(requestedPage, Math.max(0, pages - 1));
    const visible = files.slice(page * pageSize, (page + 1) * pageSize);

    useEffect(() => {
        const controller = new AbortController();
        setResults(new Map());

        async function calculate() {
            for (const file of files.slice(page * pageSize, (page + 1) * pageSize)) {
                if (controller.signal.aborted) break;
                if (file.available === false) continue;
                let result: HashState;
                try {
                    result = await api<Digests>(`/runs/${runId}/artifact-hashes?name=${encodeURIComponent(file.name)}`, {signal: controller.signal});
                } catch (error) {
                    result = error instanceof ApiError && error.status === 404 ? 'unavailable' : 'failed';
                }
                if (controller.signal.aborted) break;
                const saved = result;
                setResults(previous => new Map(previous).set(file.name, saved));
            }
        }

        void calculate();
        return () => controller.abort();
    }, [runId, files, page, attempt]);

    return <div className="artifacts-view">
        {visible.map(file => {
            const digest = results.get(file.name);
            const unavailable = file.available === false || digest === 'unavailable';
            const fileInfo = <>
                <span className="file-icon"><FileText size={20}/></span>
                <span><strong>{file.name}</strong>{file.size !== null && <small>{bytes(file.size)}</small>}</span>
            </>;
            return <article className="extracted-artifact" key={file.name}>
                {unavailable ? <div className="artifact-unavailable">{fileInfo}</div> :
                <a href={`/api/runs/${runId}/artifact?name=${encodeURIComponent(file.name)}`}>
                    {fileInfo}
                    <Download size={16}/>
                </a>}
                <div className="artifact-digests">
                    {unavailable ? <span>{tr('Файл больше недоступен. Запись о выгрузке сохранена.')}</span>
                    : digest === 'failed' ? <><span>{tr('Не удалось вычислить хеши')}</span><button className="text-button" onClick={() => setAttempt(value => value + 1)}>{tr('Повторить')}</button></> : digest ?
                        (['md5', 'sha256'] as const).map(key => <div key={key}>
                            <span>{key === 'md5' ? 'MD5' : 'SHA-256'}</span>
                            <code>{digest[key]}</code>
                            <button className="icon-button" aria-label={tr('Скопировать хеш {0}', key.toUpperCase())} title={tr('Скопировать хеш {0}', key.toUpperCase())}
                                onClick={() => navigator.clipboard.writeText(digest[key]).then(() => notify(tr('Скопировано'))).catch(failure)}><Copy size={14}/></button>
                        </div>) : <span>{tr('Вычисляем MD5 и SHA-256…')}</span>}
                </div>
                {!unavailable && <BinaryPreview runId={runId} name={file.name}/>}
            </article>;
        })}
        {pages > 1 && <div className="table-pagination"><span>{page * pageSize + 1}–{Math.min(files.length, (page + 1) * pageSize)} / {files.length}</span>
            <PageNavigation page={page} pages={pages} ready change={setPage}/></div>}
    </div>;
}

type AddressKind = 'physaddr' | 'virtaddr';
type DumpTarget = {address: string; parameter: AddressKind | null; path:string; alternatives:string[]; next_after:number|null};
type Outcome = {address:string; kind:AddressKind; status:string; files:string[]; missing_files?:string[]; partial:boolean};

const addressLabel = (kind:AddressKind) => tr(kind==='physaddr' ? 'Физический адрес' : 'Виртуальный адрес');

export function DumpFileOutcomes({runId, status}: {runId:string; status:string}) {
    const [outcomes, setOutcomes] = useState<Outcome[]|null>(null);
    const [error, setError] = useState('');
    const [attempt, setAttempt] = useState(0);
    useEffect(()=>{
        const request = new AbortController();
        setOutcomes(null);
        setError('');
        api<Outcome[]>(`/runs/${runId}/dumpfiles-outcome`,{signal:request.signal})
            .then(value=>{if (!request.signal.aborted) setOutcomes(value)})
            .catch(e=>{if (!request.signal.aborted) setError(e instanceof Error ? e.message : String(e))});
        return ()=>request.abort();
    },[runId,status,attempt]);
    const labels:Record<string,string> = {
        saved:'Файл сохранён', unavailable:'Файл извлечён, но сейчас недоступен',
        no_data:'Данные по адресу не найдены', read_error:'Ошибка чтения по адресу',
        extraction_error:'Ошибка извлечения', failed:'Ошибка запуска · см. журнал',
        queued:'В очереди', running:'Выполняется', indexing:'Индексация результатов',
        cancelled:'Отменён', interrupted:'Прерван',
    };
    if (outcomes?.length===0) return null;
    return <div className="dump-outcomes">
        <h3>{tr('Результат по адресам')}</h3>
        {error ? <div role="alert">{tr(error)} <button className="text-button" onClick={()=>setAttempt(n=>n+1)}>{tr('Повторить')}</button></div>
            : outcomes ? outcomes.map(item=><div className="dump-outcome" key={item.kind+item.address}>
                <div><code>{item.address}</code><small>{addressLabel(item.kind)}</small><strong>{tr(labels[item.status]??item.status)}</strong></div>
                {item.partial && <small>{tr('При чтении одного из кэшей возникла ошибка.')}</small>}
                {item.files.map(name=><small key={name}>{name}</small>)}
                {item.missing_files?.map(name=><small key={name}>{name} · {tr('Файл недоступен')}</small>)}
            </div>) : <p role="status">{tr('Загружаем извлечённые файлы…')}</p>}
    </div>;
}

export function FileScanPivot({runId, rowIndex, open, failure}: {
    runId: string;
    rowIndex: number;
    open: (parameter: AddressKind, addresses: string[]) => void;
    failure: (error: unknown) => void;
}) {
    const [target, setTarget] = useState<DumpTarget | null>(null);
    const [loading, setLoading] = useState(false);
    const [selected, setSelected] = useState<string[]>([]);
    const [kind, setKind] = useState<AddressKind|null>(null);
    const pending = useRef<AbortController | null>(null);
    useEffect(() => () => pending.current?.abort(), []);

    async function inspect(after?:number) {
        if (pending.current) return;
        const controller = new AbortController();
        pending.current = controller;
        setLoading(true);
        try {
            const result = await api<DumpTarget>(`/runs/${runId}/rows/${rowIndex}/dumpfiles?candidates=true&after=${after??-1}`, {signal: controller.signal});
            if (controller.signal.aborted) return;
            if (after===undefined) {
                if (result.parameter && !result.alternatives.length && result.next_after===null) {
                    open(result.parameter, [result.address]);
                    return;
                }
                setSelected([result.address]);
                setKind(result.parameter);
            }
            setTarget(previous=>({...result, alternatives:[...new Set([...(previous?.alternatives??[]),...result.alternatives])]}));
        } catch (error) {
            if (!controller.signal.aborted) failure(error);
        } finally {
            pending.current = null;
            if (!controller.signal.aborted) setLoading(false);
        }
    }

    return <div className="filescan-pivot">
        {target ? <>
            {target.path && <p title={target.path}>{target.path}</p>}
            <div className="dump-address-options" role="group" aria-label={tr('Адреса файла')}>
                {[target.address,...target.alternatives].map(address=><label key={address}>
                    <input type="checkbox" checked={selected.includes(address)} disabled={selected.length>=32 && !selected.includes(address)}
                        onChange={event=>setSelected(current=>event.target.checked ? [...current,address] : current.filter(value=>value!==address))}/><code>{address}</code>
                </label>)}
            </div>
            {target.next_after!==null && <button className="text-button" disabled={loading} onClick={()=>void inspect(target.next_after!)}>{tr('Показать ещё')}</button>}
            {!target.parameter && <><p>{tr('Тип адреса {0} не определён. Проверьте Info или выберите тип вручную.', target.address)}</p>
                <select aria-label={tr('Тип адреса')} value={kind??''} onChange={event=>setKind((event.target.value || null) as AddressKind|null)}>
                    <option value="">{tr('Тип адреса')}</option><option value="physaddr">{addressLabel('physaddr')}</option><option value="virtaddr">{addressLabel('virtaddr')}</option>
                </select></>}
            <button className="button secondary" disabled={!selected.length||!kind} onClick={()=>{if(kind)open(kind,selected)}}>
                <ArrowUpRight size={15}/>{tr('Открыть файл в DumpFiles')}
            </button></> : <button className="button secondary" disabled={loading} onClick={()=>void inspect()}>
            <ArrowUpRight size={15}/>{tr('Открыть файл в DumpFiles')}
        </button>}
    </div>;
}
