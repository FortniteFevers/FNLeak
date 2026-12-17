import {useEffect,useMemo,useState} from 'react'
import {ChevronDown,Copy,FileCode,RefreshCw,Search} from 'lucide-react'
import {local} from '../components/media'
import {toast} from '../components/Workspace'

const sources=['Hotfixes','Event flags','Keys','Shop','Status']
type Change={id:string;title:string;source:string;time:string;kind:string;before:string|null;after:string|null}
type History={events:Change[];sources:Record<string,{status:string;count:number|null}>;checked:string|null}
const format=(stamp:string)=>new Date(stamp).toLocaleString(undefined,{dateStyle:'medium',timeStyle:'short'})
const copy=(text:string)=>navigator.clipboard.writeText(text).then(()=>toast('Copied')).catch(()=>toast('Could not copy',true))

type IniRow=[string,string|null,string|null]
type IniEntry={kind:'added'|'removed'|'changed';section:string;name:string;head:string;rows:IniRow[];context:[string,string][]}
type FileDetail={versions:string[];index:number;diff:string[];entries:IniEntry[];text:string;added:number[]}
type HotfixEntry={name:string;length:number;uploaded:string;status:'new'|'changed'|'same';versions:number}
const fieldLabel=(k:string)=>k.replace(/([a-z0-9])([A-Z])/g,'$1 $2')
const sizeLabel=(n:number)=>n>=1024?(n/1024).toFixed(1)+' KB':n+' B'
const HOT=/playlist|cosmetic|athena|event|season|enabled|disabled|quest|shop|vbuck|ranked|crew|island|reload|blitz|tournament/i
const MODES=['Readable','Changes','Whole file'] as const

function IniEntryCard({e}:{e:IniEntry}){
  const fields=[...e.context,...e.rows.map(r=>[r[0],null] as const)].map(([k])=>fieldLabel(k))
  return <div className="ini-entry">
    <div className="ini-head">
      <span className={'ini-kind '+e.kind}>{e.kind.toUpperCase()}</span>
      {e.name&&<span className="ini-name">{e.name}</span>}
      {e.head&&!(e.rows.length||e.context.length)&&<span className="epic-dim">{e.head}</span>}
    </div>
    {(e.rows.length>0||e.context.length>0)&&<dl className="ini-fields">
      {e.context.map(([k,v])=><div key={k}><dt>{fieldLabel(k)}</dt><dd className="ctx">{v}</dd></div>)}
      {e.rows.map(([k,oldVal,newVal])=>e.kind==='changed'
        ?<div key={k} className="ini-field-pair">
            <div><dt>{fieldLabel(k)} before</dt><dd className="old">{oldVal??'(none)'}</dd></div>
            <div><dt>{fieldLabel(k)} after</dt><dd className="new">{newVal??'(removed)'}</dd></div>
          </div>
        :<div key={k}><dt>{fieldLabel(k)}</dt><dd className="val">{e.kind==='added'?newVal:oldVal}</dd></div>)}
    </dl>}
  </div>
}

function DiffLines({lines,query}:{lines:string[];query:string}){
  const needle=query.trim().toLowerCase()
  return <>{lines.map((line,i)=>{
    const cls=line.startsWith('@@')?'hunk':line.startsWith('+')&&!line.startsWith('+++')?'add':
      line.startsWith('-')&&!line.startsWith('---')?'del':undefined
    const match=needle&&line.toLowerCase().includes(needle)
    return <div key={i} className={['code-line',cls,match?'match':''].filter(Boolean).join(' ')}>{line||' '}</div>
  })}</>
}

function WholeFile({text,added,query,highlight}:{text:string;added:number[];query:string;highlight:boolean}){
  const lines=text.split('\n')
  const addedSet=useMemo(()=>new Set(added),[added])
  const needle=query.trim().toLowerCase()
  return <>{lines.map((line,i)=>{
    const isAdded=addedSet.has(i)
    const isHot=highlight&&!isAdded&&HOT.test(line)
    const match=needle&&line.toLowerCase().includes(needle)
    return <div key={i} className={['code-line',isAdded?'add':isHot?'hot':'',match?'match':''].filter(Boolean).join(' ')}>
      <span className="code-num">{i+1}</span>{line||' '}
    </div>
  })}</>
}

function HotfixFiles(){
  const [files,setFiles]=useState<HotfixEntry[]>()
  const [fileQuery,setFileQuery]=useState('')
  const [name,setName]=useState(''),[index,setIndex]=useState(0)
  const [mode,setMode]=useState<typeof MODES[number]>('Readable')
  const [inFile,setInFile]=useState(''),[highlight,setHighlight]=useState(false)
  const [detail,setDetail]=useState<FileDetail>(),[busy,setBusy]=useState(false),[error,setError]=useState('')
  useEffect(()=>{local<{files:HotfixEntry[]}>('epic/hotfix-files','{}').then(r=>{
    setFiles(r.files)
    if(r.files.length&&!name){setName(r.files[0].name);setMode(r.files[0].status!=='same'?'Readable':'Whole file')}
  }).catch(()=>setFiles([]))},[])
  useEffect(()=>{
    if(!name)return
    let alive=true
    setBusy(true);setError('')
    local<FileDetail>('epic/hotfix-file',JSON.stringify({name,index}))
      .then(d=>{if(alive){setDetail(d);setIndex(d.index)}})
      .catch(e=>{if(alive)setError(e instanceof Error?e.message:'Could not read this file.')})
      .finally(()=>{if(alive)setBusy(false)})
    return ()=>{alive=false}
  },[name,index])
  function pick(f:HotfixEntry){
    setName(f.name);setIndex(0);setInFile('')
    setMode(f.status!=='same'?'Readable':'Whole file')
  }
  const grouped:[string,IniEntry[]][]=[]
  for(const e of detail?.entries||[]){
    const last=grouped[grouped.length-1]
    if(last&&last[0]===(e.section||'(top of file)'))last[1].push(e)
    else grouped.push([e.section||'(top of file)',[e]])
  }
  const visibleFiles=(files||[]).filter(f=>f.name.toLowerCase().includes(fileQuery.trim().toLowerCase()))
  const lineCount=mode==='Whole file'?(detail?.text.split('\n').length||0):mode==='Changes'?(detail?.diff.length||0):undefined
  const copyText=mode==='Whole file'?detail?.text||'':mode==='Changes'?(detail?.diff||[]).join('\n'):
    (detail?.entries||[]).map(e=>`${e.kind.toUpperCase()} ${e.name}${e.head&&!e.rows.length?' '+e.head:''}`).join('\n')
  if(!files)return null
  return <section className="epic-hotfix-reader">
    <header><h2><FileCode/> Hotfix files</h2><small>The same file reader as V1</small></header>
    {!files.length?<p className="work-empty">No hotfix files saved yet. Sign in and press Check Now once to start saving them.</p>:<div className="epic-hotfix-explorer">
      <div className="epic-hotfix-files">
        <label className="epic-search"><Search aria-hidden="true"/><input type="search" aria-label="Search files" placeholder="Search files" value={fileQuery} onChange={e=>setFileQuery(e.target.value)}/></label>
        <div className="epic-hotfix-list">
          {visibleFiles.map(f=><button type="button" key={f.name} aria-pressed={f.name===name} onClick={()=>pick(f)}>
            <div className="row"><b>{f.name}</b>{f.status!=='same'&&<small className={'pill '+f.status}>{f.status==='new'?'NEW':'CHANGED'}</small>}</div>
            <small>{f.uploaded?f.uploaded.slice(0,10):'—'} · {sizeLabel(f.length)}{f.versions>1?' · '+f.versions+' versions':''}</small>
          </button>)}
          {!visibleFiles.length&&<p className="work-empty">No files match.</p>}
        </div>
      </div>
      <div className="epic-hotfix-view">
        <div className="work-tools epic-toolbar">
          <label className="epic-search"><Search aria-hidden="true"/><input type="search" aria-label="Search in file" placeholder="Search in file" value={inFile} onChange={e=>setInFile(e.target.value)}/></label>
          <div className="explore-segment" role="group" aria-label="View mode">{MODES.map(m=><button key={m} aria-pressed={mode===m} onClick={()=>setMode(m)}>{m}</button>)}</div>
          {!!detail?.versions.length&&<div className="epic-hotfix-nav"><ChevronDown aria-hidden="true"/>
            <select aria-label="Version" value={index} onChange={e=>setIndex(Number(e.target.value))}>
              {detail.versions.map((v,i)=><option key={i} value={i}>{v}{i+1<detail.versions.length?' (vs '+detail.versions[i+1]+')':' (first saved copy)'}</option>)}
            </select>
          </div>}
          <button onClick={()=>copy(copyText)}><Copy/> Copy</button>
        </div>
        {error&&<p className="bad" role="alert">{error}</p>}
        {busy&&!detail&&<div className="skeleton" aria-label="Loading hotfix file"/>}
        {mode==='Readable'&&detail&&!detail.entries.length&&!error&&<p className="work-empty">Only spacing or ordering changed in this version.</p>}
        {mode==='Readable'&&<div className="epic-ini-view">
          {grouped.map(([section,entries])=><div key={section}>
            <div className="ini-section">{section}</div>
            {entries.map((e,i)=><IniEntryCard key={i} e={e}/>)}
          </div>)}
        </div>}
        {mode==='Changes'&&<div className="epic-code-view">{detail&&<DiffLines lines={detail.diff} query={inFile}/>}</div>}
        {mode==='Whole file'&&<div className="epic-code-view">{detail&&<WholeFile text={detail.text} added={detail.added} query={inFile} highlight={highlight}/>}</div>}
        <div className="epic-hotfix-foot">
          <small>{lineCount!==undefined?lineCount.toLocaleString()+' lines':''}</small>
          {mode==='Whole file'&&<label><input type="checkbox" checked={highlight} onChange={e=>setHighlight(e.target.checked)}/>Highlight playlists, events and flags</label>}
        </div>
      </div>
    </div>}
  </section>
}

export function EpicChanges(){
  const [data,setData]=useState<History>(),[busy,setBusy]=useState(false),[error,setError]=useState('')
  const [source,setSource]=useState(''),[query,setQuery]=useState(''),[limit,setLimit]=useState(50)
  useEffect(()=>{
    let active=true
    local<History>('epic/changes').then(value=>{if(active)setData(value)})
      .catch(()=>{if(active)setError('Could not open the local changes history.')})
    return ()=>{active=false}
  },[])
  async function check(){
    setBusy(true);setError('')
    try{setData(await local<History>('epic/check-changes','{}'));setLimit(50)}
    catch(e){setError(e instanceof Error?e.message:'The check failed.')}
    finally{setBusy(false)}
  }
  const visible=data?.events.filter(row=>(!source||row.source===source)&&
    [row.title,row.before,row.after].some(value=>value?.toLowerCase().includes(query.trim().toLowerCase())))||[]
  return <section className="epic-changes">
    <header>
      <div><h2>Fortnite changes</h2><small>{data?.checked?'Last checked '+format(data.checked):'No snapshot yet'}</small></div>
      <button className="primary" onClick={check} disabled={busy||!data}><RefreshCw/> {busy?'Checking…':'Check Now'}</button>
    </header>
    {error&&<p className="bad" role="alert">{error}</p>}
    <dl className="epic-source-grid">
      {sources.map(name=>{
        const state=data?.sources[name]
        return <div key={name}><dt>{name}{state?.count!=null&&<b>{state.count.toLocaleString()}</b>}</dt>
          <dd className={state?.status==='Current'?'good':undefined}>{state?.status||'Not checked'}</dd></div>
      })}
    </dl>
    <div className="work-tools epic-toolbar">
      <input type="search" aria-label="Search changes" placeholder="Search changes" value={query} onChange={e=>{setQuery(e.target.value);setLimit(50)}}/>
      <select aria-label="Change source" value={source} onChange={e=>{setSource(e.target.value);setLimit(50)}}>
        <option value="">All sources</option>{sources.map(name=><option key={name}>{name}</option>)}
      </select>
    </div>
    {!visible.length&&<p className="work-empty">{!data?.checked?'The first check sets your baseline.':
      data.events.length?'No changes match these filters.':'No changes recorded between successful checks yet.'}</p>}
    <div className="epic-change-list">
      {visible.slice(0,limit).map(row=><details key={row.id}>
        <summary><span>{row.title}</span><small>{row.source} · {row.kind} · {format(row.time)}</small></summary>
        <dl><div><dt>Before</dt><dd>{row.before??'Not listed'}</dd></div><div><dt>After</dt><dd>{row.after??'Not listed'}</dd></div></dl>
      </details>)}
    </div>
    {visible.length>limit&&<button onClick={()=>setLimit(n=>n+50)}>Show More</button>}
    <HotfixFiles/>
  </section>
}
