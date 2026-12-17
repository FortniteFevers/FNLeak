import {useEffect,useState,type FormEvent} from 'react'
import {Activity,Copy,ExternalLink,Search} from 'lucide-react'
import {copyImage,local} from '../components/media'
import {imageUrl,request} from '../cosmeticData'
import {toast} from '../components/Workspace'

const post=<T,>(path:string,data:object={})=>local<T>(path,JSON.stringify(data))
const copy=(text:string)=>navigator.clipboard.writeText(text).then(()=>toast('Copied')).catch(()=>toast('Could not copy',true))
const number=(n?:number)=>n?.toLocaleString()??'—'
type Stat={wins:number;kills:number;kd:number;winRate:number;matches:number}
type Player={account:{name:string};battlePass:{level:number;progress:number};stats:{all:Record<string,Stat>};image?:string}
export function PlayerStats(){
  const [name,setName]=useState(''),[account,setAccount]=useState('epic'),[key,setKey]=useState('')
  const [format,setFormat]=useState('rectangle'),[image,wantImage]=useState(true)
  const [data,show]=useState<Player>(),[error,fail]=useState(''),[busy,work]=useState(false)
  async function submit(e:FormEvent<HTMLFormElement>){
    e.preventDefault()
    work(true);fail('');show(undefined)
    try{show(await post<Player>('player-stats',{name,account,key,format,image}))}
    catch(e){fail((e as Error).message)}
    finally{work(false)}
  }
  const modes={overall:'Overall',solo:'Solo',duo:'Duos',squad:'Squads',ltm:'LTM'}
  return <main className="work-page migrated-page"><h1>Player Stats</h1>
    <form className="migration-section" onSubmit={submit}>
      <div className="work-tools">
        <input aria-label="Player name" placeholder="Player name" value={name} maxLength={64} onChange={e=>setName(e.target.value)}/>
        <select aria-label="Account platform" value={account} onChange={e=>setAccount(e.target.value)}><option value="epic">Epic</option><option value="psn">PlayStation</option><option value="xbl">Xbox</option></select>
        <input type="password" aria-label="Fortnite-API key" placeholder="Fortnite-API key" maxLength={256} autoComplete="off" value={key} onChange={e=>setKey(e.target.value)}/>
        <button className="primary" disabled={busy||!name.trim()||!key.trim()}><Search/> Look Up</button>
      </div>
      <div className="work-tools"><label><input type="checkbox" checked={image} onChange={e=>wantImage(e.target.checked)}/>Generate image</label>
      {image&&<select aria-label="Card format" value={format} onChange={e=>setFormat(e.target.value)}><option value="rectangle">Rectangle</option><option value="square">Square</option><option value="vertical">Vertical</option></select>}
      {!key&&<a href="https://dash.fortnite-api.com/" target="_blank" rel="noreferrer">Get an API key <ExternalLink/></a>}</div>
    </form>
    {busy&&<div className="skeleton" aria-label="Loading player stats"/>}
    {error&&<p role="alert" className="bad">{error}</p>}
    {data&&<section className="migration-section"><h2>{data.account.name||name}</h2><small>Lifetime Battle Royale · Battle Pass level {number(data.battlePass.level)}</small>
      <table><thead><tr>{['Mode','Wins','Kills','K/D','Win rate','Matches'].map(c=><th key={c}>{c}</th>)}</tr></thead>
        <tbody>{Object.entries(data.stats.all).map(([m,v])=><tr key={m}><td>{modes[m as keyof typeof modes]||m}</td><td>{number(v.wins)}</td><td>{number(v.kills)}</td><td>{number(v.kd)}</td><td>{number(v.winRate)}%</td><td>{number(v.matches)}</td></tr>)}</tbody></table>
      {data.image&&<><img className="stats-art" src={imageUrl(data.image)} alt="Generated player stats card"/><div className="work-tools">
        <button onClick={()=>copyImage(imageUrl(data.image!)).then(()=>toast('Image copied')).catch(()=>toast('Could not copy image',true))}><Copy/> Copy Image</button>
        <button onClick={()=>request('open',{token:data.image}).catch(()=>toast('Could not open image',true))}>Open Image</button></div></>}
    </section>}
  </main>
}
type MonitorStatus={status:string;next?:number;post?:boolean;interval?:number}
type Feed={names:string[];states:Record<string,MonitorStatus>;feed:{name:string;time:string;text:string;posted:boolean;error?:string}[];canPost:boolean}
export function Monitors({active}:{active:boolean}){
  const [data,set]=useState<Feed>(),[interval,setIntervalSeconds]=useState(120),[region,setRegion]=useState('NAC')
  const [postToX,allow]=useState(false),[busy,setBusy]=useState(''),[error,fail]=useState('')
  const [now,setNow]=useState(Date.now)
  useEffect(()=>{
    if(!active)return
    let alive=true,timer:number
    async function tick(){
      try{const next=await local<Feed>('monitors/state');if(alive){set(next);setNow(Date.now());fail('')}}
      catch{if(alive)fail('Cannot reach the monitor service.')}
      if(alive)timer=window.setTimeout(tick,1500)
    }
    tick()
    return ()=>{alive=false;clearTimeout(timer)}
  },[active])
  async function change(name:string,run:boolean){
    if(run&&postToX&&!confirm('Automatically post '+name.toLowerCase()+' updates to X while FNLeak is open?'))return
    setBusy(name)
    try{await post('monitors/'+(run?'start':'stop'),{name,interval,region,post:postToX});set(await local<Feed>('monitors/state'))}
    catch(e){toast((e as Error).message,true)}
    finally{setBusy('')}
  }
  return <main className="work-page migrated-page">
    <header><h1>Monitors</h1><small><Activity/> Runs while FNLeak is open</small></header>
    <div className="work-tools">
      <label>Check every <select value={interval} onChange={e=>setIntervalSeconds(+e.target.value)}>{[60,120,300,900,1800].map(n=><option key={n} value={n}>{n/60} min</option>)}</select></label>
      <label>Tournament region <select value={region} onChange={e=>setRegion(e.target.value)}>{['NAC','NAW','EU','BR','ASIA','ME','OCE'].map(r=><option key={r}>{r}</option>)}</select></label>
      <label><input type="checkbox" disabled={!data?.canPost} checked={postToX} onChange={e=>allow(e.target.checked)}/>Auto-post to X</label>
      {data&&!data.canPost&&<small>X not configured</small>}
    </div>
    {error&&<p role="alert" className="bad">{error}</p>}
    <div className="migration-list">{data?.names.map(name=>{
      const status=data.states[name],running=!!status&&status.status!=='Stopped'
      return <div className="monitor-row" key={name}><b>{name}</b><small>{status?.status||'Stopped'}{status?.post&&running?' · Posting to X':''}
        {status?.next?' · Next check in '+Math.max(0,Math.ceil(status.next-now/1000))+'s':''}</small>
        <button disabled={busy===name||status?.status==='Stopping'} onClick={()=>change(name,!running)}>{running?'Stop':'Start'}</button></div>
    })}</div>
    <h2>Activity</h2>
    {!data?.feed.length?<p className="work-empty">No changes detected yet.</p>:<div className="migration-list">{data.feed.map((entry,i)=>
      <details key={entry.time+i}><summary>{entry.name} <small>{new Date(entry.time).toLocaleTimeString()} · {entry.posted?'Posted to X':entry.error?'Post failed':'Local alert'}</small></summary>
        <p>{entry.text}</p><button onClick={()=>copy(entry.text)}><Copy/> Copy post text</button></details>)}</div>}
  </main>
}
