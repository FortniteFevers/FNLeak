import {useEffect,useMemo,useRef,useState} from 'react'
import {ArrowLeft,ArrowRight,Star,ChevronDown,ChevronLeft,ChevronRight,X,Zap} from 'lucide-react'
import {Batch,Cosmetic,Listing,Pool,counts,filter,imageUrl,load,request,settings,sorts,sourceName,types} from './cosmeticData'
import {Preview} from './Preview'
import './cosmetics.css'
import type {MergeCard} from './pages/Merger'
import {Tile,Splitter} from './components/Locker'
import {busy as jobBusy,stopCards} from './components/Jobs'
import {toast} from './components/Workspace'

function SourceRow({id,choose}:{id:string;choose:()=>void}){
  const [summary,set]=useState({count:'',text:id==='everything'?'Every cosmetic in the game':'Counting…'})
  useEffect(()=>{
    if(id==='everything')return
    load(id).then(({items,patch})=>set({count:items.length.toLocaleString(),
      text:(patch?'Patch '+patch+' · ':'')+(counts(items).breakdown||'No cosmetics inside')}))
      .catch(()=>set({text:'Unavailable',count:''}))
  },[id])
  return <button onClick={choose}><span>{sourceName(id)}<small>{summary.text}</small></span><b>{summary.count}</b></button>
}

const empty:Pool={items:[],patch:''}
export function Cosmetics({paks,offers,refresh,focus,watchRequest,sendToMerger,batch,acceptBatch,refreshJobs,showBatch}:{batch?:Batch;acceptBatch:(job:Batch)=>void;refreshJobs:()=>void;showBatch:number;sendToMerger:(cards:MergeCard[])=>void;watchRequest:number;focus:number;paks:string[];offers:Record<string,Listing>;refresh:number}){
  const input=useRef<HTMLInputElement>(null)
  const [watched,saveWatched]=useState(new Set<string>())
  const [only,watchOnly]=useState(false)
  const busy=useRef(new Set<string>())
  useEffect(()=>{if(focus)input.current?.focus()},[focus])
  useEffect(()=>{
    const sync=()=>request<string[]>('watchlist').then(ids=>saveWatched(new Set(ids))).catch(()=>toast('Watchlist unavailable',true))
    sync()
    window.addEventListener('shop-wishlist-changed',sync)
    return ()=>window.removeEventListener('shop-wishlist-changed',sync)
  },[])
  async function watch(item:Cosmetic){
    if(busy.current.has(item.id))return
    busy.current.add(item.id)
    try{
      const result=await request<{watched:boolean}>('watch',{id:item.id})
      saveWatched(old=>{
        const next=new Set(old)
        if(result.watched)next.add(item.id)
        else next.delete(item.id)
        return next
      })
      if(only)go(0)
      toast(item.name+(result.watched?' added to watchlist':' removed from watchlist'))
    }catch{toast('Could not update watchlist',true)}
    finally{busy.current.delete(item.id)}
  }
  const [source,setSource]=useState('new')
  const [pool,setPool]=useState(empty)
  const [status,setStatus]=useState('Loading cosmetics…')
  const [attempt,retry]=useState(0)
  const [notice,tell]=useState('')
  const [popup,open]=useState('')
  const [q,search]=useState('')
  const [history,save]=useState<string[]>(()=>JSON.parse(localStorage.searches||'[]'))
  const [recent,remember]=useState<Cosmetic[]>([])
  const [kinds,setKinds]=useState<string[]>([])
  const [rarity,setRarity]=useState('')
  const [sort,setSort]=useState('Newest')
  const [page,go]=useState(0)
  const [selecting,select]=useState(false)
  const [picked,pick]=useState(new Set<string>())
  const [visible,show]=useState(localStorage.preview!=='off')
  const [current,view]=useState<Cosmetic>()
  const [dismissed,dismiss]=useState<string>()
  const job=batch&&(jobBusy(batch)||batch.id!==dismissed)?batch:undefined
  useEffect(()=>{if(showBatch)dismiss(undefined)},[showBatch])
  const [starting,start]=useState(false)
  const [zoom,enlarge]=useState('')
  const modal=useRef<HTMLDialogElement>(null)
  const strip=useRef<HTMLDivElement>(null)
  const grid=useRef<HTMLDivElement>(null)
  const running=starting||jobBusy(job)
  const {kinds:totals,tiers}=useMemo(()=>counts(pool.items),[pool])
  const candidates=useMemo(()=>only?pool.items.filter(c=>watched.has(c.id)):pool.items,[only,pool,watched])
  const results=useMemo(()=>filter(candidates,q,kinds,rarity,sort),[candidates,q,kinds,rarity,sort])
  const everything=source==='everything'
  const limit=everything?60:Math.max(results.length,1)
  const offset=page*limit
  const count=picked.size||(everything?0:results.length)
  const matches=history.filter(t=>t.toLowerCase().includes(q.toLowerCase())&&q!==t).slice(0,8)
  useEffect(()=>{
    let active=true
    setPool(empty);setStatus('Loading cosmetics…')
    load(source).then(p=>{if(active){setPool(p);setStatus('')}})
      .catch(()=>{if(active)setStatus('Could not load cosmetics.')})
    return ()=>{active=false}
  },[source,attempt])
  useEffect(()=>{
    if(!popup)return
    function close(e:Event){
      if(!(e.target as Element).closest('.'+popup+'-wrap'))open('')
    }
    function esc(e:KeyboardEvent){if(e.key==='Escape')open('')}
    document.addEventListener('pointerdown',close)
    document.addEventListener('keydown',esc)
    return ()=>{document.removeEventListener('pointerdown',close);document.removeEventListener('keydown',esc)}
  },[popup])
  useEffect(()=>{if(zoom)modal.current?.showModal()},[zoom])
  useEffect(()=>{grid.current?.scrollTo(0,0)},[page,results,!!job])
  function reset(){
    go(0);tell('');if(!running)dismiss(batch?.id)
  }
  function choose(id:string){
    open('');watchOnly(false);setSource(id);retry(n=>n+1);setRarity('');setKinds([]);pick(new Set());reset()
    strip.current?.scrollTo(0,0)
  }
  const handled=useRef(0)
  useEffect(()=>{
    if(!watchRequest||watchRequest===handled.current)return
    handled.current=watchRequest
    if(running){toast('Finish generation before changing sources',true);return}
    choose('everything')
    watchOnly(true)
    search('')
    select(false)
  },[watchRequest])
  function rememberSearch(text=q.trim()){
    if(text.length<2)return
    const list=[text,...history.filter(t=>t.toLowerCase()!==text.toLowerCase())].slice(0,12)
    save(list);localStorage.searches=JSON.stringify(list)
  }
  function click(item:Cosmetic){
    if(selecting){
      const next=new Set(picked)
      if(!next.delete(item.id))next.add(item.id)
      pick(next)
    }else preview(item)
  }
  function preview(item:Cosmetic){
      view(item);show(true);localStorage.preview='on';rememberSearch()
      remember(old=>[item,...old.filter(c=>c.id!==item.id)].slice(0,12))
  }
  async function generate(){
    if(!count){tell('Pick a source, or turn on Select and tick some cards.');return}
    if(count>250&&!confirm('Generate '+count.toLocaleString()+' PNG files in V2? This may use significant disk space.'))return
    start(true);tell('');open('')
    const items=picked.size?pool.items.filter(i=>picked.has(i.id)):results
    try{
      acceptBatch(await request<Batch>('generate',{source,ids:items.map(i=>i.id),...settings(),featured:localStorage.featured==='on'}))
    }catch{tell('Could not start generation. Check for another running batch.')}
    finally{start(false)}
  }
  function cards(items:Cosmetic[]){
    return <div className="cos-grid">{items.map(c=>{
      const selected=picked.has(c.id)
      return <Tile key={c.id} item={c} active={selecting?selected:current?.id===c.id}
        selecting={selecting} watched={watched.has(c.id)} shop={!!offers[c.id]}
        click={()=>click(c)} preview={()=>preview(c)} watch={()=>watch(c)}/>
    })}</div>
  }
  const groups=new Map<string,Cosmetic[]>()
  results.slice(offset,offset+limit).forEach(c=>{
    const name=sort==='Rarity'?c.tier:sort==='Type'?types.find(([v])=>v===c.kind)?.[1]||c.type:''
    if(!groups.has(name))groups.set(name,[])
    groups.get(name)!.push(c)
  })
  return <main className="cosmetics">
    <div className="cos-top">
      <h1>Cosmetics</h1>
      <div className="source-wrap">
        <button disabled={running} onClick={()=>open(popup==='source'?'':'source')}>Source: {sourceName(source)}{!status&&' · '+pool.items.length.toLocaleString()} <ChevronDown/></button>
        {popup==='source'&&<div className="cos-menu">
          {['everything','new',...paks].map((id,i)=><div key={id}>
            {i===2&&<h4>UNLOCKED PAKS · {paks.length}</h4>}
            <SourceRow id={id} choose={()=>choose(id)}/>
          </div>)}
        </div>}
      </div>
      <button className="cos-gen" disabled={running||!!status} onClick={generate}><Zap/>{running?'Generating…':picked.size?'Generate '+count+' selected':everything?'Generate…':'Generate all '+count}</button>
      <button onClick={()=>{show(!visible);localStorage.preview=visible?'off':'on'}}>{visible?'Hide':'Show'} preview</button>
      <button onClick={()=>request('open',{}).catch(()=>tell('Could not open folder.'))}>Open Icons Folder</button>
    </div>
    <div className="cos-search">
      <div className="history-wrap">
        <input ref={input} type="search" value={q} placeholder="Search by name, set, or cosmetic ID" onFocus={()=>open('history')} onClick={()=>open('history')}
          onChange={e=>{search(e.target.value);reset();open('history')}}
          onKeyDown={e=>{
            if(e.key==='Enter'){rememberSearch();open('')}
            if(e.key==='Escape'){search('');reset();open('')}
          }}/>
        {popup==='history'&&!!matches.length&&<div className="cos-menu">
          <h4>RECENT SEARCHES</h4>
          {matches.map(t=><button key={t} onClick={()=>{search(t);rememberSearch(t);reset();open('')}}>{t}</button>)}
          <button onClick={()=>{save([]);localStorage.removeItem('searches');open('')}}>Clear searches</button>
        </div>}
      </div>
      <button title="Watched in this source" aria-pressed={only} onClick={()=>{watchOnly(!only);reset()}}><Star/> {only?'Watching':'Watched'}</button>
      <button aria-pressed={selecting} onClick={()=>select(!selecting)}>{selecting?'Selecting':'Select'}</button>
      {selecting&&<><button onClick={()=>pick(new Set(results.map(c=>c.id)))}>All</button>
        <button onClick={()=>pick(new Set())}>Clear</button></>}
    </div>
    <div className="cos-types">
      <button title="Previous types" onClick={()=>strip.current?.scrollBy({left:-280,behavior:document.documentElement.dataset.motion==='Reduced'||matchMedia('(prefers-reduced-motion: reduce)').matches?'instant':'smooth'})}><ChevronLeft/></button>
      <div ref={strip} onWheel={e=>{if(Math.abs(e.deltaY)>Math.abs(e.deltaX))e.currentTarget.scrollLeft+=e.deltaY}}>
        {types.map(([id,label])=>{
          const n=id?totals.get(id):pool.items.length
          if(!n&&!status)return null
          return <button key={id} aria-pressed={id?kinds.includes(id):!kinds.length} onClick={()=>{
            setKinds(!id?[]:kinds.includes(id)?kinds.filter(k=>k!==id):[...kinds,id]);reset()
          }}><img src={'/locker/'+(id||'all')+'.png'} alt=""/>{label}<span>{n?.toLocaleString()}</span></button>
        })}
      </div>
      <button title="Next types" onClick={()=>strip.current?.scrollBy({left:280,behavior:document.documentElement.dataset.motion==='Reduced'||matchMedia('(prefers-reduced-motion: reduce)').matches?'instant':'smooth'})}><ChevronRight/></button>
    </div>
    <div className="cos-filter">
      <select aria-label="Rarity" value={rarity} onChange={e=>{setRarity(e.target.value);reset()}}>
        <option value="">All rarities</option>{tiers.map(([id,label])=><option key={id} value={id}>{label}</option>)}
      </select>
      <div>{sorts.map(s=><button key={s} aria-pressed={s===sort} onClick={()=>{setSort(s);reset()}}>{s}</button>)}</div>
    </div>
    {job&&<div className="cos-progress"><progress value={job.done} max={job.total}/>
      {job.done}/{job.total} · {job.state==='running'&&job.stopping?'stopping':job.state}{!!job.failed&&' · '+job.failed+' failed'}
      {!!job.cards.length&&!running&&<button onClick={()=>sendToMerger(job.cards.map(c=>({name:c.id,url:imageUrl(c.token)})))}>Send to Merger</button>}
      {job.merged&&<button onClick={()=>enlarge(imageUrl(job.merged!))}>View merge</button>}
      {job.stage&&<span role="status">{job.stage}</span>}
      {running?<button disabled={job.state!=='running'||job.stopping} onClick={()=>stopCards(job,refreshJobs)}>Stop</button>:
        <button onClick={()=>dismiss(batch?.id)}>Back to cosmetics</button>}
    </div>}
    <div className="cos-body" style={{'--preview':(Number(localStorage.previewWidth)||330)+'px'} as React.CSSProperties}>
      <div className="cos-browser" ref={grid}>
        {job?<div className="generated">{job.cards.map(c=><button key={c.id} title={c.id} onClick={()=>enlarge(imageUrl(c.token))}>
          <img loading="lazy" src={imageUrl(c.token)} alt={c.id}/></button>)}</div>:
        status.startsWith('Loading')?<div className="cos-grid">{Array.from({length:18},(_,i)=><div key={i} className="skeleton"/>)}</div>:status?<p>{status} {status.startsWith('Could')&&<button onClick={()=>retry(n=>n+1)}>Retry</button>}</p>:
        <>
          {everything&&!only&&!q&&!rarity&&!kinds.length&&!!recent.length&&<><h3>Recently viewed</h3>{cards(recent)}</>}
          {!results.length&&<h3>{!pool.items.length?'No cosmetics detected.':only?'No watched cosmetics match this source and filters.':'No matching cosmetics'}</h3>}
          {[...groups].map(([name,items])=><div key={name}>{name&&<h3>{name} · {items.length}</h3>}{cards(items)}</div>)}
        </>}
      </div>
      {visible&&<Splitter/>}
      {visible&&(current?<Preview watched={watched.has(current.id)} toggle={()=>watch(current)} item={current} offer={offers[current.id]} enlarge={enlarge} refresh={refresh}/>:<div className="cos-detail cos-wait">Pick a cosmetic</div>)}
    </div>
    <div className="cos-foot">
      <span role="status">{notice||status||results.length.toLocaleString()+(results.length===1?' cosmetic':' cosmetics')+(pool.patch?' · patch '+pool.patch:'')}</span>
      <button disabled={!page||!!job} title="Previous page" onClick={()=>go(page-1)}><ArrowLeft/></button>
      {results.length>limit&&<span>{offset+1}-{Math.min(offset+limit,results.length)} of {results.length.toLocaleString()}</span>}
      <button disabled={offset+limit>=results.length||!!job} title="Next page" onClick={()=>go(page+1)}><ArrowRight/></button>
    </div>
    <dialog ref={modal} onClose={()=>enlarge('')} onClick={()=>modal.current?.close()}>
      <button title="Close"><X/></button>{zoom&&<img src={zoom} alt="Full size"/>}
    </dialog>
  </main>
}
