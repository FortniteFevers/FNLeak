import {useEffect,useRef,useState} from 'react'
import {Activity,ArrowUpRight,FolderOpen,Square,X} from 'lucide-react'
import {local} from './media'
import {request,type Batch} from '../cosmeticData'
import {toast} from './Workspace'

export type ShopJob={id:string;state:string;date?:string;stage?:string;progress?:number}
type Snapshot={cards?:Batch;shop?:ShopJob}
export const busy=(job?:{state:string})=>job?.state==='running'||job?.state==='merging'

export function useJobs(){
  const [jobs,setJobs]=useState<Snapshot>({})
  const [offline,setOffline]=useState(false)
  const [retry,kick]=useState(0)
  const revision=useRef(0)
  function refresh(){revision.current++;kick(n=>n+1)}
  function accept<T extends keyof Snapshot>(key:T,job:Snapshot[T]){
    setJobs(old=>({...old,[key]:job}))
    refresh()
  }
  useEffect(()=>{
    let alive=true,timer:number
    async function poll(){
      const version=revision.current
      let delay=3500
      try{
        const data=await local<Snapshot>('jobs')
        if(!alive||version!==revision.current)return
        const next={cards:data.cards?.id?data.cards:undefined,shop:data.shop?.id?data.shop:undefined}
        setJobs(next)
        setOffline(false)
        if(busy(next.cards)||busy(next.shop))delay=750
      }catch{
        if(alive&&version===revision.current)setOffline(true)
      }
      if(alive&&version===revision.current)timer=window.setTimeout(poll,delay)
    }
    poll()
    return ()=>{alive=false;clearTimeout(timer)}
  },[retry])
  return {jobs,offline,refresh,accept}
}

export async function stopCards(job:Batch,refresh:()=>void){
  try{await request('stop',{id:job.id});refresh()}
  catch{toast('Could not stop generation. Try again.',true)}
}

type Props={jobs:Snapshot;offline:boolean;refresh:()=>void;openCards:()=>void;openShop:(date?:string)=>void}
export function JobTray({jobs,offline,refresh,openCards,openShop}:Props){
  const [open,show]=useState(false)
  const root=useRef<HTMLDivElement>(null)
  const trigger=useRef<HTMLButtonElement>(null)
  const count=Number(busy(jobs.cards))+Number(busy(jobs.shop))
  const {cards,shop}=jobs
  const state=(job:{state:string;stopping?:boolean})=>job.state==='running'&&job.stopping?'Stopping':({
    running:'Running',merging:'Merging',complete:'Complete',error:'Failed',stopped:'Stopped',
  } as Record<string,string>)[job.state]||job.state
  useEffect(()=>{
    if(!open)return
    function pointer(e:PointerEvent){if(!root.current?.contains(e.target as Node))show(false)}
    function key(e:KeyboardEvent){if(e.key==='Escape'){show(false);trigger.current?.focus()}}
    document.addEventListener('pointerdown',pointer)
    document.addEventListener('keydown',key)
    return ()=>{document.removeEventListener('pointerdown',pointer);document.removeEventListener('keydown',key)}
  },[open])
  function go(action:()=>void){show(false);action()}
  function folder(action:Promise<unknown>){action.catch(()=>toast('Could not open the output folder.',true))}
  return <div className="job-tray" ref={root}>
    <button ref={trigger} className="job-trigger" aria-expanded={open} aria-controls="job-tray-panel" onClick={()=>show(!open)}>
      <Activity/> Jobs{count>0&&<b aria-label={count+' running'}>{count}</b>}
    </button>
    {open&&<section id="job-tray-panel" className="job-tray-panel" aria-label="Generation jobs">
      <header><h2>Jobs</h2><button title="Close jobs" aria-label="Close jobs" onClick={()=>{show(false);trigger.current?.focus()}}><X/></button></header>
      {offline&&<div className="job-line"><span>Status unavailable</span><button onClick={refresh}>Reconnect</button></div>}
      {!cards&&!shop&&!offline&&<p>No generation jobs yet.</p>}
      {cards&&<div className="job-entry">
        <div className="job-line"><b>Cosmetics</b><small>{state(cards)}</small></div>
        {busy(cards)&&<progress aria-label="Cosmetics generation progress" max={Math.max(1,cards.total)} value={cards.done}/>}
        <small>{cards.done} of {cards.total} processed{cards.failed?' · '+cards.failed+' failed':''}</small>
        {cards.stage&&<p>{cards.stage}</p>}
        <div className="job-actions">
          <button onClick={()=>go(openCards)}><ArrowUpRight/> {busy(cards)?'View progress':'View results'}</button>
          {!!cards.cards.length&&<button title="Open cards folder" aria-label="Open cards folder" onClick={()=>folder(request('open-batch',{id:cards.id}))}><FolderOpen/></button>}
          {cards.state==='running'&&<button disabled={cards.stopping} onClick={()=>stopCards(cards,refresh)}><Square/> Stop</button>}
        </div>
      </div>}
      {shop&&<div className="job-entry">
        <div className="job-line"><b>Item Shop</b><small>{state(shop)}</small></div>
        {busy(shop)&&<progress aria-label="Item Shop generation progress" max={1} value={shop.progress}/>}
        <small>{shop.stage||shop.date}</small>
        <div className="job-actions">
          <button onClick={()=>go(()=>openShop(shop.date))}><ArrowUpRight/> {shop.date?'View saved shop':'Open Item Shop'}</button>
          {shop.date&&<button title="Open shop folder" aria-label="Open shop folder" onClick={()=>folder(local('shop/open',JSON.stringify({date:shop.date})))}><FolderOpen/></button>}
        </div>
      </div>}
    </section>}
  </div>
}
