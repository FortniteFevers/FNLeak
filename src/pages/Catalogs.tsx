import {useEffect,useRef,useState} from 'react'
import {Copy,Download,ExternalLink,FolderOpen,RefreshCw,Search,X} from 'lucide-react'
import {copyImage,local} from '../components/media'
import {toast} from '../components/Workspace'
import {imageUrl,request} from '../cosmeticData'

function useFeed<T>(path:string){
  const [value,put]=useState<T>(),[error,fail]=useState(false),[pending,busy]=useState(true),[rev,refresh]=useState(0)
  useEffect(()=>{
    let alive=true
    busy(true);fail(false);put(undefined)
    local<T>(path).then(v=>{if(alive)put(v)}).catch(()=>{if(alive)fail(true)}).finally(()=>{if(alive)busy(false)})
    return ()=>{alive=false}
  },[path,rev])
  return {value,error,pending,refresh:()=>refresh(n=>n+1)}
}
function Status({pending,error,empty}:{pending:boolean;error:boolean;empty:boolean}){
  return pending?<div className="skeleton" aria-label="Loading"/>:error?<p role="alert">Could not load data. Refresh to retry.</p>:empty?<p className="work-empty">No results.</p>:null
}
function Refresh({run,pending}:{run:()=>void;pending:boolean}){
  return <button onClick={run} disabled={pending} aria-label="Refresh" title="Refresh"><RefreshCw/></button>
}
type Playlist={name:string;ids:string[];sizes:number[];description:string;added:string;new:boolean}
type Mode={name:string;code:string|null;about:string;color:string}
type Metrics={days:{date:string;peak?:number;players?:number;plays?:number;minutes?:number}[];d1?:number|null;d7?:number|null}
type Island={code?:string;title?:string;creator?:string;stats?:Metrics;error?:string}
const report=(e:Error)=>toast(e.message,true)
const copy=(text:string)=>navigator.clipboard.writeText(text).then(()=>toast('Copied')).catch(report)
const send=<T,>(path:string,data:object)=>local<T>(path,JSON.stringify(data))
const num=(v?:number)=>v?.toLocaleString()??'—'
function ModeArt({mode,revision}:{mode:Mode;revision:number}){
  const [failed,fail]=useState(false)
  return <div className="mode-art" style={{backgroundColor:mode.color}}>
    {!failed&&<img loading="lazy" src={'/api/explore/mode-art?name='+encodeURIComponent(mode.name)+'&rev='+revision} alt="" onError={()=>fail(true)}/>}
  </div>
}
function Figures({data}:{data:Metrics}){
  const latest=data.days.at(-1)
  if(!latest)return <small>No recent daily player numbers.</small>
  const peaks=data.days.filter(d=>d.peak!==undefined)
  const max=Math.max(1,...peaks.map(d=>d.peak||0))
  return <><small>{latest.date} UTC</small>
    <div className="mode-stats">{[['Peak CCU',latest.peak],['Unique players',latest.players],['Plays',latest.plays],['Avg. minutes',latest.minutes]].map(([label,n])=>
      <div key={label}><b>{num(n as number|undefined)}</b><small>{label}</small></div>)}</div>
    {(data.d1!=null||data.d7!=null)&&<small>{[data.d1!=null?'1-day retention '+Math.round(data.d1*100)+'%':'',data.d7!=null?'7-day retention '+Math.round(data.d7*100)+'%':''].filter(Boolean).join(' · ')}</small>}
    {peaks.length>1&&<div className="mode-chart" aria-label="Daily peak concurrent players">
      {peaks.map(d=><div key={d.date}><small>{num(d.peak)}</small><i style={{height:Math.max(3,(d.peak||0)/max*70)}}/><small>{d.date.slice(5)}</small></div>)}
    </div>}
  </>
}
function modePost(name:string,metrics?:Metrics|null){
  const day=metrics?.days.filter(d=>d.peak!==undefined).at(-1)
  return (day?name+' peaked at '+num(day.peak)+' players on '+day.date:name)+'\n\n#Fortnite #FNLeak'
}
export function GameModes(){
  const modes=useFeed<Mode[]>('explore/modes'),playlists=useFeed<Playlist[]>('explore/playlists')
  const [q,search]=useState(''),[selected,choose]=useState<Mode>(),[playlist,pickPlaylist]=useState<Playlist>(),[metricsByCode,setMetrics]=useState<Record<string,Metrics|null>>({})
  const [code,setCode]=useState(''),[island,setIsland]=useState<Island>(),[islandBusy,checking]=useState(false),[revision,refreshArt]=useState(0)
  const [detail,setDetail]=useState<'mode'|'playlist'|'island'>('mode')
  useEffect(()=>{if(modes.value?.length)choose(old=>old||modes.value![0])},[modes.value])
  useEffect(()=>{
    if(!modes.value)return
    let alive=true
    setMetrics({})
    for(const {code} of modes.value){
      if(!code)continue
      local<Metrics>('explore/mode-stats?code='+encodeURIComponent(code)).then(
        metrics=>{if(alive)setMetrics(old=>({...old,[code]:metrics}))},
        ()=>{if(alive)setMetrics(old=>({...old,[code]:null}))},
      )
    }
    return ()=>{alive=false}
  },[modes.value])
  const metrics=selected?.code?metricsByCode[selected.code]:undefined
  async function lookup(e:React.FormEvent){
    e.preventDefault();checking(true);setDetail('island');setIsland(undefined)
    try{setIsland(await local<Island>('explore/mode-island?code='+encodeURIComponent(code)))}
    catch{setIsland({error:'Could not look up this island. Try again.'})}
    finally{checking(false)}
  }
  const filtered=(playlists.value||[]).filter(p=>[p.name,p.description,...p.ids].join(' ').toLowerCase().includes(q.trim().toLowerCase()))
  return <main className="work-page migrated-page modes-parity">
    <header><h1>Game Modes</h1><div>
      <button onClick={()=>send('explore/mode-folder',{}).catch(report)}><FolderOpen/> Image folder</button>
      <Refresh run={()=>{modes.refresh();playlists.refresh();refreshArt(n=>n+1)}} pending={playlists.pending}/>
    </div></header>
    <div className="work-tools">
      <input type="search" aria-label="Search playlists" placeholder="Search playlists" value={q} onChange={e=>search(e.target.value)}/>
      <form className="work-tools mode-lookup" onSubmit={lookup}><input aria-label="Island code" placeholder="Island code" maxLength={60} value={code} onChange={e=>setCode(e.target.value)}/>
        <button className="primary" disabled={!code.trim()||islandBusy}><Search/> Look Up</button></form>
    </div>
    <div className="mode-layout">
      <div className="mode-library" tabIndex={0} aria-label="Mode and playlist catalog">
        <div className="migration-cards mode-tiles">{modes.value?.map(mode=>{
          const peaks=mode.code?metricsByCode[mode.code]?.days.flatMap(d=>d.peak===undefined?[]:[d.peak])||[]:[]
          const last=peaks.at(-1),previous=peaks.at(-2)
          const delta=last!=null&&previous?Math.round((last-previous)/previous*100):0
          return <button key={mode.name} aria-pressed={detail==='mode'&&mode===selected} onClick={()=>{choose(mode);setDetail('mode')}}>
          <ModeArt key={revision} mode={mode} revision={revision}/><b>{mode.name}</b><small>{last==null?mode.about:num(last)+' peak players'}{delta!==0&&<span className={delta>0?'good':'bad'}> · {delta>0?'+':''}{delta}%</span>}</small></button>
        })}</div>
        <h2>Playlists <small>{filtered.length}</small></h2>
        <Status pending={playlists.pending} error={playlists.error} empty={!filtered.length}/>
        <div className="migration-list mode-playlists">{filtered.map(p=><button key={p.name} aria-pressed={detail==='playlist'&&p===playlist} onClick={()=>{pickPlaylist(p);setDetail('playlist')}}>
          <b>{p.name}</b> {p.new&&<small className="good">New</small>} <small>{p.sizes.length?'Team '+p.sizes.join(' / '):''}</small>
        </button>)}</div>
      </div>
      <section className="mode-inspector" aria-label="Mode details">
        {detail==='mode'&&selected&&<>
          <ModeArt key={selected.name+revision} mode={selected} revision={revision}/>
          <h2>{selected.name}</h2><small>{selected.about}</small>
          {selected.code?<>{metrics?<Figures data={metrics}/>:<small role="status">{metrics===null?'Could not load player numbers. Try Refresh.':'Loading daily metrics…'}</small>}
            <div className="work-tools"><button onClick={()=>copy(modePost(selected.name,metrics))}><Copy/> Copy post</button>
            <a href={'https://www.fortnite.com/creative/island-codes/'+encodeURIComponent(selected.code)} target="_blank" rel="noreferrer">Fortnite <ExternalLink/></a></div>
          </>:<small>No separate player numbers for this mode.</small>}
        </>}
        {detail==='island'&&<><h2>{island?.title||'Island lookup'}</h2>
          {islandBusy?<p role="status">Loading island…</p>:island?.error?<p role="alert">{island.error}</p>:island&&<>
            <small>{[island.code,island.creator&&'by '+island.creator].filter(Boolean).join(' · ')}</small>
            {island.stats?<Figures data={island.stats}/>:<small>Daily metrics unavailable.</small>}
            <div className="work-tools"><button onClick={()=>copy(modePost(island.title||island.code||'',island.stats))}><Copy/> Copy post</button>
              <a href={'https://fortnite.gg/island/'+encodeURIComponent(island.code||'')} target="_blank" rel="noreferrer">Fortnite.gg <ExternalLink/></a></div>
          </>}
        </>}
        {detail==='playlist'&&playlist&&<>
          <h2>{playlist.name}</h2><small>{[playlist.added?.slice(0,10),playlist.sizes.length&&'Team '+playlist.sizes.join(' / ')].filter(Boolean).join(' · ')}</small>
          <p>{playlist.description}</p><ul>{playlist.ids.map((id,i)=><li key={id+i}><code>{id}</code></li>)}</ul>
          <div className="work-tools"><button onClick={()=>copy('Fortnite playlist: '+playlist.name+'\n'+playlist.added.slice(0,10)+'\n\n#Fortnite #FNLeak')}><Copy/> Copy post</button>
            {!!playlist.ids.length&&<button onClick={()=>copy(playlist.ids[0])}>Copy ID</button>}</div>
        </>}
      </section>
    </div>
  </main>
}

type Reward={kind?:string;value?:string;quantity?:number;threshold?:number;criterion?:string}
type Window={id:string;mode:string;matches?:number;team?:string;win?:number;elim?:number;standing:boolean;rewards:Reward[]}
type Cup={id:string;title:string;begin:string;end:string;type:string;round?:string;level?:number;mobile:boolean;description:string;image?:string;windows:Window[]}
type Leaderboard={updated?:string;entries:{rank:number;points:number;names:string[]}[]}
type Poster={token:string;text:string}
const regions=['NAC','NAW','EU','BR','ASIA','ME','OCE']
const filters=['All','Cash','Cosmetic','Ranked','Mobile']
const clock=(time:string)=>new Date(time).toLocaleTimeString(undefined,{hour:'numeric',minute:'2-digit'})
const dateLabel=(time:string)=>new Date(time).toLocaleDateString(undefined,{weekday:'long',month:'short',day:'numeric'})
function countdown(cup:Cup,now:number){
  const live=Date.parse(cup.begin)<=now
  const mins=Math.max(0,Math.ceil((Date.parse(live?cup.end:cup.begin)-now)/60000))
  return (live?'Ends in ':'Starts in ')+(mins>=1440?Math.floor(mins/1440)+'d ':'')+(mins>=60?Math.floor(mins/60)%24+'h ':'')+mins%60+'m'
}
function rewardsFor(w:Window){
  return w.rewards.filter(r=>r.kind==='ecomm'||r.kind==='game'&&r.value&&!r.value.startsWith('CosmeticVariantToken:')||r.kind==='token')
}
function CupDetails({cup,region,now,openBoard,makeCard}:{cup:Cup;region:string;now:number;openBoard:(cup:Cup,w:Window)=>void;makeCard:(cup:Cup)=>void}){
  const rewards=useFeed<Record<string,{name?:string;icon?:string}>>('explore/tournament-rewards?region='+region+'&session='+cup.id)
  return <div className="cup-expanded"><p>{cup.description}</p>
    {cup.windows.map((w,i)=><section key={w.id+i} className="cup-format">
      <div><h3>{w.mode}</h3><p>{[w.team,w.matches&&w.matches+' matches',cup.level&&'Level '+cup.level+'+',cup.mobile&&'Mobile only'].filter(Boolean).join(' · ')}</p>
        <small>{w.win!=null?'Victory Royale: '+w.win+' points':''}{w.elim!=null?' · '+w.elim+' per elimination':''}</small></div>
      <div><h3>Prizes</h3>{rewardsFor(w).slice(0,20).map((r,j)=>{
        const item=rewards.value?.[(r.value||'').split(':')[1]?.toLowerCase()]
        const condition=r.criterion==='rank'?'Top '+num(r.threshold):r.criterion==='value'?num(r.threshold)+' points':r.criterion==='percentile'&&r.threshold!=null?'Top '+(r.threshold*100)+'%':''
        return <div className="cup-prize" key={j}>
          {item?.icon&&<img src={item.icon} loading="lazy" alt=""/>}
          <span>{r.kind==='ecomm'?num(r.quantity)+' '+r.value:r.kind==='token'?'Advances':item?.name||r.value}</span><small>{condition}</small>
        </div>
      })}{!rewardsFor(w).length&&<small>No prizes listed.</small>}</div>
      <div>{Date.parse(cup.begin)<=now?w.standing&&<button onClick={()=>openBoard(cup,w)}>Leaderboard</button>:<small>Standings open when the session starts.</small>}</div>
    </section>)}
    <button onClick={()=>makeCard(cup)}><Download/> Share image</button>
  </div>
}
export function Tournaments(){
  const [region,select]=useState(regions.includes(localStorage.cupRegion)?localStorage.cupRegion:'NAC')
  const [kind,filter]=useState('All'),[q,search]=useState(''),[limit,more]=useState(40),[expanded,expand]=useState('')
  const [now,setNow]=useState(Date.now)
  const [panel,setPanel]=useState<{title:string;board?:Window;cup:Cup}>(),[poster,showPoster]=useState<Poster>(),[board,showBoard]=useState<Leaderboard>(),[issue,fail]=useState('')
  const modal=useRef<HTMLDialogElement>(null)
  useEffect(()=>{const timer=setInterval(()=>setNow(Date.now()),1000);return ()=>clearInterval(timer)},[])
  const feed=useFeed<Cup[]>('explore/tournaments?region='+region)
  const rows=(feed.value||[]).filter(c=>{
    if(Date.parse(c.end)<=now||!c.title.toLowerCase().includes(q.trim().toLowerCase()))return false
    const rewards=c.windows.flatMap(rewardsFor)
    return kind==='All'||(kind==='Mobile'&&c.mobile)||(kind==='Ranked'&&/ranked/i.test(c.title+' '+c.type))
      ||(kind==='Cash'&&(c.type==='CashCup'||rewards.some(r=>r.kind==='ecomm')))
      ||(kind==='Cosmetic'&&c.type!=='RankedCup'&&rewards.some(r=>r.kind==='game'))
  })
  const first=rows[0]
  const featured=first?.mobile&&kind!=='Mobile'?rows.find(c=>!c.mobile&&dateLabel(c.begin)===dateLabel(first.begin))||first:first
  useEffect(()=>{
    if(!panel)return
    let alive=true
    fail('');showPoster(undefined);showBoard(undefined)
    if(!modal.current?.open)modal.current?.showModal()
    const session=panel.cup.id
    if(panel.board)local<Leaderboard>('explore/leaderboard?'+new URLSearchParams({region,session,window:panel.board.id}))
      .then(result=>{if(alive)showBoard(result)}).catch(()=>{if(alive)fail('Could not load the leaderboard.')})
    else send<Poster>('explore/tournament-card',{region,session})
      .then(result=>{if(alive)showPoster(result)}).catch(e=>{if(alive)fail(e.message)})
    return ()=>{alive=false}
  },[panel,region])
  const makeCard=(cup:Cup)=>setPanel({title:'Share tournament',cup})
  const openBoard=(cup:Cup,w:Window)=>setPanel({title:'Leaderboard · '+w.mode,board:w,cup})
  const days=new Map<string,Cup[]>()
  for(const cup of rows.slice(0,limit)){
    const label=dateLabel(cup.begin)
    days.set(label,[...(days.get(label)||[]),cup])
  }
  return <main className="work-page migrated-page tournament-page">
    <header><h1>Tournaments</h1><div><select aria-label="Region" value={region} onChange={e=>{select(e.target.value);localStorage.cupRegion=e.target.value;more(40);expand('')}}>{regions.map(r=><option key={r}>{r}</option>)}</select><Refresh run={feed.refresh} pending={feed.pending}/></div></header>
    {featured&&<section className="cup-featured">
      {featured.image?.startsWith('https://')&&<img src={featured.image} alt=""/>}
      <div><small>{Date.parse(featured.begin)<=now?'LIVE NOW':'NEXT UP'} · {region}</small>
        <h2>{featured.title}</h2><p>{[dateLabel(featured.begin),clock(featured.begin)+'–'+clock(featured.end),featured.round].filter(Boolean).join(' · ')}</p>
        <strong>{countdown(featured,now)}</strong>
        <button onClick={()=>makeCard(featured)}><Download/> Share image</button>
      </div>
    </section>}
    <div className="work-tools">{filters.map(f=><button key={f} aria-pressed={f===kind} onClick={()=>{filter(f);more(40)}}>{f}</button>)}
      <input type="search" aria-label="Search tournaments" placeholder="Search tournaments" value={q} onChange={e=>{search(e.target.value);more(40)}}/></div>
    <Status pending={feed.pending} error={feed.error} empty={!rows.length}/>
    {[...days].map(([day,cups])=><section className="cup-day" key={day}><h2>{day}</h2>{cups.map(c=><div key={c.id} className="cup-row">
      <button aria-expanded={expanded===c.id} onClick={()=>expand(expanded===c.id?'':c.id)}>
        <span><b>{c.title}</b><small>{[c.round,...new Set(c.windows.map(w=>w.mode)),c.mobile&&'Mobile'].filter(Boolean).join(' · ')}</small></span>
        <small>{Date.parse(c.begin)<=now?'Live now':clock(c.begin)}</small>
      </button>
      {expanded===c.id&&<CupDetails cup={c} region={region} now={now} makeCard={makeCard} openBoard={openBoard}/>}
    </div>)}</section>)}
    {rows.length>limit&&<button onClick={()=>more(limit+40)}>Show more ({rows.length-limit} left)</button>}
    <dialog ref={modal} className="cup-dialog" onClose={()=>setPanel(undefined)}>{panel&&<section>
      <header><h2>{panel.title}</h2><button aria-label="Close" onClick={()=>modal.current?.close()}><X/></button></header>
      <p>{panel.cup.title}</p>
      {!poster&&!board&&<p role="status">{issue||(panel.board?'Loading standings…':'Building image…')}</p>}
      {board&&(board.entries.length?<><small>{board.updated?'Updated '+new Date(board.updated).toLocaleString():''}</small>
        <table><thead><tr><th>Rank</th><th>Players</th><th>Points</th></tr></thead><tbody>
          {board.entries.map((row,i)=><tr key={i}><td>#{row.rank}</td><td>{row.names.join(' · ')}</td><td>{num(row.points)}</td></tr>)}
        </tbody></table></>:<p>No scores yet.</p>)}
      {poster&&<><img src={imageUrl(poster.token)} alt="Tournament share image"/><div className="work-tools">
        <button onClick={()=>copy(poster.text)}><Copy/> Copy post</button>
        <button onClick={()=>copyImage(imageUrl(poster.token)).then(()=>toast('Image copied')).catch(report)}><Copy/> Copy image</button>
        <button onClick={()=>request('open',{token:poster.token}).catch(report)}>Open saved image</button></div></>}
    </section>}</dialog>
  </main>
}
