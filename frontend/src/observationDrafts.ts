import {api} from './api';
import type {LabelColor} from './types';

// Keep raw tag input until the analyst commits, including partial tags and separators.
export type Observation = {note:string; tags:string; color:LabelColor; pinned:boolean};
export type ObservationInput = Omit<Observation,'tags'> & {tags:string[]};
type DraftResponse = {saved:Observation; draft:Observation|null};
type Pending = {data:Observation; timer?:ReturnType<typeof setTimeout>; done:(ok:boolean)=>void};

// A row has one ordered stream of draft writes and explicit bookmark commits.
// The URL contains all three identifiers and stays fixed when the inspector unmounts.
export class ObservationDrafts {
    private pending = new Map<string,Pending>();
    private writing = new Map<string,Promise<void>>();

    constructor(private request:typeof api=api, private delay=500) {}

    private enqueue(path:string, task:()=>Promise<void>){
        const previous = this.writing.get(path);
        const next = (previous ?? Promise.resolve()).catch(()=>{}).then(task).finally(()=>{
            if(this.writing.get(path)===next) this.writing.delete(path);
        });
        this.writing.set(path,next);
        return next;
    }

    async load(path:string){
        await this.writing.get(path)?.catch(()=>{});
        const stored = await this.request<DraftResponse>(path);
        return {...stored,draft:this.pending.get(path)?.data ?? stored.draft};
    }

    edit(path:string, data:Observation, done:(ok:boolean)=>void){
        clearTimeout(this.pending.get(path)?.timer);
        const pending = {data,done,timer:setTimeout(()=>void this.flush(path).catch(()=>{}),this.delay)};
        this.pending.set(path,pending);
    }

    flush(path:string):Promise<void>{
        const pending = this.pending.get(path);
        if(!pending) return this.writing.get(path) ?? Promise.resolve();
        clearTimeout(pending.timer);
        return this.enqueue(path,async()=>{
            if(this.pending.get(path)!==pending) return;
            try{
                await this.request(path,{method:'PUT',body:JSON.stringify(pending.data)});
                if(this.pending.get(path)===pending){
                    this.pending.delete(path);
                    pending.done(true);
                }
            }catch(error){
                if(this.pending.get(path)===pending) pending.done(false);
                throw error;
            }
        });
    }

    commit(path:string, save:()=>Promise<void>){
        const pending = this.pending.get(path);
        clearTimeout(pending?.timer);
        return this.enqueue(path,async()=>{
            await save(); // The server deletes the matching draft in the same transaction.
            if(this.pending.get(path)===pending) this.pending.delete(path);
        });
    }

    async flushAll(){
        while(this.pending.size || this.writing.size){
            const paths = new Set([...this.pending.keys(),...this.writing.keys()]);
            await Promise.all([...paths].map(path=>this.flush(path)));
        }
    }
}

export const observationDrafts = new ObservationDrafts();
