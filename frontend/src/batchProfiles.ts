import type {Case,Plugin} from './types';

export type BatchRequest = {plugin:string; params:Record<string,unknown>};
export type BatchProfile = {id:string; name:string; os:string; runs:BatchRequest[]};
export type Preset = 'triage'|'process'|'files';

const presets:Record<string,Record<Preset,string[]>> = {
    windows: {
        triage:['info','pslist','pstree','cmdline','netscan'],
        process:['pslist','pstree','psscan','cmdline','dlllist','handles'],
        files:['filescan','mftscan','handles'],
    },
    linux: {
        triage:['banners','pslist','pstree','psaux','sockstat'],
        process:['pslist','pstree','psaux','envars','librarylist'],
        files:['lsof','listfiles','mountinfo'],
    },
    mac: {
        triage:['banners','pslist','pstree','netstat'],
        process:['pslist','pstree','psaux','maps'],
        files:['lsof','listfiles','mount'],
    },
    generic: {triage:['banners'],process:[],files:[]},
};

export function compatibleWithCase(plugin:Plugin, active?:Case) {
    return !active || plugin.os==='generic' || ((active.source_kind??'memory')==='memory' &&
        (active.os==='unknown'||active.os===plugin.os));
}

export function presetRuns(key:Preset, plugins:Plugin[], filter:string, active?:Case):BatchRequest[] {
    const platform = active?.os && active.os!=='unknown' ? active.os : filter;
    const names = (presets[platform]??presets.generic)[key];
    return names.flatMap(name=>{
        const match = plugins.find(p=>p.os===(name==='banners'?'generic':platform)
            && p.name.toLowerCase()===name && !/deprecated/i.test(p.description) && compatibleWithCase(p,active));
        return match ? [{plugin:match.id, params:{}}] : [];
    });
}

export function needsDumpWarning(plugin:string, params:Record<string,unknown>) {
    return plugin==='windows.memmap.Memmap' && params.dump===true && !/[^,\s]/.test(String(params.pid??''));
}
