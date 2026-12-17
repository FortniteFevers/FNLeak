import { useEffect, useRef, useState } from 'react'
import {createRoot} from 'react-dom/client'
import {RefreshCw,Check,ChevronDown,X,Pencil,Trash2} from 'lucide-react'
import {Sidebar} from './Sidebar'
import {useDashboard,type Story} from './data'
import './style.css'
import {JobTray,useJobs} from './components/Jobs'
import './styles/jobs.css'
import {GameModes,Tournaments} from './pages/Catalogs'
import {Weapons} from './pages/Weapons'
import './styles/weapons.css'
import {PlayerStats,Monitors} from './pages/AccountTools'
import {EpicData} from './pages/EpicData'
import './styles/epic.css'
import './styles/migrated.css'
import {MapViewer} from './pages/MapViewer'
import {JamTracks} from './pages/JamTracks'
import {CreatorCode} from './pages/CreatorCode'
import './styles/explore.css'
import {Cosmetics} from './Cosmetics'

import {Appearance,Feedback,Palette,toast} from './components/Workspace'
import './styles/workspace.css'
import './styles/tools.css'
import {Merger,type MergeCard} from './pages/Merger'
import {Shop} from './pages/Shop'
import './styles/classic.css'

function Countdown(){
  const [now,setNow] = useState(Date.now)
  useEffect(()=>{
    const timer = setInterval(()=>setNow(Date.now()),1000)
    return ()=>clearInterval(timer)
  },[])
  const s = 86400 - Math.floor(now/1000)%86400
  return <b>{Math.floor(s/3600)}h {String(Math.floor(s/60)%60).padStart(2,'0')}m {String(s%60).padStart(2,'0')}s</b>
}

function Key({value}:{value:string|null}){
  const [message,set] = useState('')
  if(!value) return <span>Locked</span>
  const key = '0x'+value.replace(/^0x/i,'').toUpperCase()
  async function copy(){
    try {await navigator.clipboard.writeText(key);set('Copied');toast('Key copied')}
    catch {set('Select key')}
    setTimeout(()=>set(''),3500)
  }
  return <div className="key"><code>{message==='Select key'?key:key.slice(0,6)+'…'+key.slice(-4)}</code>
    <button onClick={copy}>{message==='Copied'?<Check/>:null}{message||'Copy'}</button></div>
}

const defaults = ['new','offers','returns','fresh']
function savedTiles():string[]{
  try {
    const keys = JSON.parse(localStorage.tiles)
    if(Array.isArray(keys) && keys.length===4 && new Set(keys).size===4 &&
       keys.every(k=>[...defaults,'leaving','changes','locked'].includes(k))) return keys
  } catch {}
  return defaults
}

async function png(url:string){
  const img = new Image()
  img.src=url
  await img.decode()
  const canvas=document.createElement('canvas')
  canvas.width=img.naturalWidth
  canvas.height=img.naturalHeight
  canvas.getContext('2d')!.drawImage(img,0,0)
  return new Promise<Blob>((resolve,reject)=>canvas.toBlob(b=>b?resolve(b):reject(),'image/png'))
}

function News({stories}:{stories:Story[]}){
  const [selected,select]=useState(0)
  const [feedback,set]=useState('')
  const story=stories[selected]||stories[0]
  async function copy(kind:string){
    try {
      if(kind==='image') await navigator.clipboard.write([new ClipboardItem({'image/png':png(story.url)})])
      else await navigator.clipboard.writeText(story.title+'\n\n'+story.body)
      set(kind);toast("News "+kind+" copied")
    } catch {set('failed')}
    setTimeout(()=>set(''),1800)
  }
  return <section className="news">
    <article>
      <div className={'news-feature'+(story.url?' with-art':'')}>
        {story.url&&<img src={story.url} alt=""/>}
        <div className="news-headline"><h2>{story.title}</h2></div>
      </div>
      <div className="news-body">
        <p>{story.body}</p>
        <div className="news-actions">{['image','text'].map(k=><button key={k} disabled={k==='image'&&!story.url} onClick={()=>copy(k)}>
          {feedback===k?'Copied':'Copy '+k}</button>)}{feedback==='failed'&&<span role="status">Copy failed</span>}</div>
      </div>
    </article>
    <div className="stories" aria-label="Fortnite news stories">{stories.map((item,i)=>
      <button key={i} aria-pressed={story===item} onClick={()=>{select(i);set('')}}>
        <span className="story-thumb">{item.url&&<img src={item.url} alt=""/>}</span>
        <span><strong>{item.title}</strong><span>{item.body}</span></span>
      </button>)}</div>
  </section>
}

function App(){
  const {jobs,offline,refresh:refreshJobs,accept}=useJobs()
  const [showBatch,showResults]=useState(0)
  const [showArchive,openArchive]=useState<{date:string}>()
  const [page,setPage]=useState('Dashboard')
  const [visited,visit]=useState(new Set(['Dashboard']))
  const [incoming,send]=useState<MergeCard[]>([])
  const [revision,bump]=useState(0)
  function navigate(value:boolean|string){
    const next=typeof value==='boolean'?(value?'Cosmetics':'Dashboard'):value
    if(page==='Settings'&&next!=='Settings')bump(n=>n+1)
    visit(old=>new Set([...old,next]))
    setPage(next)
  }
  const [consoleShown,showConsole]=useState(false)
  const [cacheMessage,setCacheMessage]=useState('')
  const [collapsed,toggle] = useState(localStorage.collapsed==='yes')
  function collapse(){
    localStorage.collapsed=collapsed?'no':'yes'
    toggle(!collapsed)
  }
  const [palette,commands]=useState(false)
  const [focus,focusSearch]=useState(0)
  const [watchRequest,openWatch]=useState(0)
  const drag=useRef<number|null>(null)
  useEffect(()=>{
    function key(e:KeyboardEvent){
      if((e.metaKey||e.ctrlKey)&&e.key.toLowerCase()==='k'){
        e.preventDefault()
        if(!document.querySelector('dialog[open]'))commands(true)
      }
    }
    window.addEventListener('keydown',key)
    return ()=>window.removeEventListener('keydown',key)
  },[])
  const [auto,setAuto] = useState(localStorage.auto!=='off')
  const {data:d,pending,failed,checked,refresh,sources} = useDashboard(auto)
  const [panel,open] = useState<string>('')
  const dialog = useRef<HTMLDialogElement>(null)
  useEffect(()=>{if(panel) dialog.current?.showModal()},[panel])
  const {shop,keys,status,cosmetics,season,news,art} = d
  const services = status?.services||[]
  const ok = services.filter(s=>s.status==='operational').length
  const healthy=ok===services.length
  const coreOK=services.filter(s=>['Login','Game Services','Matchmaking'].includes(s.name)).every(s=>s.status==='operational')
  const end=Date.parse(season?.end||'')
  const start=Date.parse(season?.start||d.modes?.start||'')
  const days=Math.ceil((end-Date.now())/86400000)
  const percent=Math.min(100,Math.max(0,Math.round(100*(Date.now()-start)/(end-start))))
  const banner=art?.images[cosmetics?.version?.split('.')[0]||'']||Object.values(art?.images||{}).at(-1)
  const unlocked=keys?.paks.filter(p=>p.key).length||0
  const files=keys?.paks.reduce((sum,p)=>sum+p.files,0)
  const [threshold,change]=useState(Number(localStorage.days)||360)
  const returns=shop?.returns.filter(([gap])=>gap>=threshold)
  const moves=shop?.moves
  const [tiles,save]=useState(savedTiles)
  const [slot,edit]=useState(0)
  const metrics:Record<string,[string,number|undefined,string,React.ReactNode]>={
    new:['New cosmetics',cosmetics?.count,'#4ade80',cosmetics?.detail],
    offers:['Shop offers',shop?.offers,'#60a5fa',shop?.prices],
    returns:['Back after '+threshold+'+ days',returns?.length,'#facc15',returns?.length?'Longest: '+returns[0][1]+', '+returns[0][0].toLocaleString()+' days':''],
    fresh:['New in shop',shop?.fresh,'#5eead4',shop?.rarities],
    leaving:['Leaving soon',shop?.leaving,'#fb923c',<>in <Countdown/></>],
    changes:[moves?.since?'Price changes':'On sale now',moves?.since?moves.count:moves?.sale,'#f472b6',moves?.since?moves.down+' cheaper · '+moves.up+' pricier since '+moves.since:'Price tracking starts today'],
    locked:['Locked paks',keys&&keys.paks.length-unlocked,'#c4b5fd',keys&&unlocked+' of '+keys.paks.length+' unlocked']
  }
  function pick(key?:string){
    const next=[...tiles]
    if(key){
      const i=tiles.indexOf(key)
      if(i>=0) next[i]=tiles[slot]
      next[slot]=key
    }
    save(key?next:defaults)
    localStorage.tiles=JSON.stringify(key?next:defaults)
    dialog.current?.close()
  }
  const modes=d.modes?.names||[]
  const failures=failed.filter(k=>k!=='modes')
  async function clearImages(){
    try {
      const result=await fetch('/api/clear-images',{method:'POST',headers:{'X-FNLeak':'dashboard'}})
      setCacheMessage(result.ok?'Cache cleared':'Could not clear cache')
    } catch {setCacheMessage('Could not clear cache')}
  }
  return <div className={collapsed?'shell compact':'shell'}>
    <Sidebar page={page} navigate={navigate} toggle={collapse} commands={()=>commands(true)} count={cosmetics?.count} open={navigate}/>
    <Feedback/>
    {palette&&<Palette close={()=>commands(false)} actions={{
      Dashboard:()=>navigate(false),Cosmetics:()=>navigate(true),
      "Game Modes":()=>navigate("Game Modes"),Tournaments:()=>navigate("Tournaments"),Weapons:()=>navigate("Weapons"),
      "Player Stats":()=>navigate("Player Stats"),"Epic Data":()=>navigate("Epic Data"),Monitors:()=>navigate("Monitors"),
      Merger:()=>navigate("Merger"),"Item Shop":()=>navigate("Item Shop"),"Jam Tracks":()=>navigate("Jam Tracks"),"Map Viewer":()=>navigate("Map Viewer"),"Creator Code":()=>navigate("Creator Code"),
      'Search cosmetics':()=>{navigate(true);focusSearch(n=>n+1)},
      'Open full watchlist':()=>{navigate(true);openWatch(n=>n+1)},
      'Dynamic paks':()=>open('Dynamic paks'),'Epic status':()=>open('Epic status'),
      'Refresh dashboard':()=>{refresh();toast('Refreshing dashboard')},
      Settings:()=>navigate('Settings'),Console:()=>navigate('Console'),
      'Toggle sidebar':collapse,'Toggle console':()=>showConsole(!consoleShown),
      'Clear image cache…':()=>{setCacheMessage('');open('Clear Cache')}
    }}/>}
    <main hidden={page!=="Dashboard"}><div className="content">
    {art?.notice&&<div className="warning maintenance-notice" role="status">{art.notice.split('\n').map((notice,i)=><p key={i}>{notice}</p>)}</div>}
    {!!failures.length&&<button className="warning" onClick={()=>navigate('Console')}>Could not refresh {failures.join(', ')}. View console</button>}
    <section className="hero">
      {banner?.startsWith('https://')&&<img src={banner} alt="" onError={e=>e.currentTarget.hidden=true}/>}
      <div>{art?.event&&<strong>{art.event}</strong>}
        <h2>{season?.name||'Fortnite'}</h2>
        <span>{cosmetics?.version&&'Build '+cosmetics.version}{days>0&&'  ·  Season ends in '+days+' days'}</span>
        {Number.isFinite(percent)&&<div className="progress"><div><i style={{width:percent+'%'}}/></div>{percent}%</div>}
      </div>
      <div className="timer"><small>SHOP RESETS IN</small><Countdown/>
        {status&&<div className={coreOK?'good':'bad'}><i/>{coreOK?'Fortnite servers online':'Fortnite service issues'}</div>}
        <div className="modes">{modes.slice(0,3).map(m=><span key={m}>{m}</span>)}{modes.length>3&&<span title={modes.slice(3).join(', ')}>+{modes.length-3}</span>}</div>
      </div>
    </section>
    <section className="metrics">{tiles.map((key,i)=>{
      const [label,value,color,detail]=metrics[key]
      return <article key={key} draggable onDragStart={e=>{
        drag.current=i
        e.dataTransfer.setData('text/plain',label)
        e.dataTransfer.effectAllowed='move'
      }} onDragEnd={()=>drag.current=null} onDragOver={e=>{if(drag.current!==null)e.preventDefault()}}
      onDrop={e=>{
        e.preventDefault()
        if(drag.current===null)return
        const next=tiles.slice()
        next.splice(i,0,...next.splice(drag.current,1))
        drag.current=null
        save(next)
        localStorage.tiles=JSON.stringify(next)
      }}>
        <button className="metric" onClick={()=>key==='new'?navigate(true):open(key==='locked'?'Dynamic paks':label)}>
          <b style={{color}}>{value?.toLocaleString()??(pending.length?<span className="skeleton"/>:'—')}</b>{label}<small>{detail}</small>
        </button>
        <button className="edit" title={'Edit '+label} onClick={()=>{edit(i);open('Choose a stat')}}><Pencil/></button>
      </article>
    })}</section>
    <section className="duo">
      <article><h3>AES KEY<span>{keys?.version&&'v'+keys.version}{!!files&&'  ·  '+files.toLocaleString()+' dynamic files'}</span></h3>
        {keys?<div className="row"><Key value={keys.main}/>
        <button onClick={()=>open('Dynamic paks')}>{unlocked}/{keys.paks.length} paks unlocked <ChevronDown/></button></div>:'—'}
      </article>
      <button className="service" onClick={()=>open('Epic status')}><h3>EPIC STATUS
        {status&&<span className={healthy?'good':'bad'}>{healthy?'All systems go':'Service issues'}</span>}</h3>
        {status&&<><div><i className={healthy?'good':'bad'}/>{ok} of {services.length} Fortnite services operational</div>
        <span>{status.note}{checked&&'  ·  checked '+checked}</span></>}
      </button>
    </section>
    {news?.length?<News stories={news}/>:failed.includes('news')?<p>News unavailable</p>:<div aria-label="Loading news" className="skeleton news-loading"/>}
    </div></main>
    {visited.has("Cosmetics")&&<div className="cos-slot" hidden={page!=="Cosmetics"}>
      <Cosmetics batch={jobs.cards} acceptBatch={job=>accept('cards',job)} refreshJobs={refreshJobs} showBatch={showBatch} sendToMerger={cards=>{send(cards);navigate("Merger")}} watchRequest={watchRequest} focus={focus} refresh={revision} paks={keys?.paks.filter(p=>p.key).map(p=>p.name)||[]} offers={shop?.listings||{}}/>
    </div>}
    {visited.has('Merger')&&<div className="work-slot" hidden={page!=='Merger'}><Merger incoming={incoming}/></div>}
    {visited.has('Item Shop')&&<div className="work-slot" hidden={page!=='Item Shop'}><Shop active={page==="Item Shop"} job={jobs.shop} acceptJob={job=>accept("shop",job)} showArchive={showArchive}/></div>}
    {visited.has('Map Viewer')&&<div className="work-slot" hidden={page!=='Map Viewer'}><MapViewer active={page==='Map Viewer'}/></div>}
    {visited.has('Jam Tracks')&&<div className="work-slot" hidden={page!=='Jam Tracks'}><JamTracks/></div>}
    {visited.has('Creator Code')&&<div className="work-slot" hidden={page!=='Creator Code'}><CreatorCode/></div>}
    {Object.entries({ 'Game Modes':GameModes, 'Tournaments':Tournaments, 'Weapons':Weapons, 'Player Stats':PlayerStats, 'Epic Data':EpicData }).map(([name,Page])=>
      visited.has(name)&&<div className="work-slot" key={name} hidden={page!==name}><Page/></div>)}
    {visited.has('Monitors')&&<div className="work-slot" hidden={page!=='Monitors'}><Monitors active={page==='Monitors'}/></div>}

    {page==='Settings'&&<main className="work-page classic-settings">
      <h1>Settings</h1>
      <section><h2>Appearance</h2><Appearance/></section>
      <section><h2>Image Generation</h2>
        <label>Card style <select defaultValue={localStorage.cardStyle||'new'} onChange={e=>localStorage.cardStyle=e.target.value}>
          {['new','cataba','standard','clean','large'].map(v=><option key={v} value={v}>{v[0].toUpperCase()+v.slice(1)}</option>)}</select></label>
        <label>Watermark <input maxLength={80} defaultValue={localStorage.watermark||''} onChange={e=>localStorage.watermark=e.target.value}/></label>
        <label><input type="checkbox" defaultChecked={localStorage.sourceTag!=='off'} onChange={e=>localStorage.sourceTag=e.target.checked?'on':'off'}/> Show item source</label>
        <label><input type="checkbox" defaultChecked={localStorage.merge!=='off'} onChange={e=>localStorage.merge=e.target.checked?'on':'off'}/> Merge generated cards</label>
      </section>
      <section><h2>Dashboard</h2>
        <label>Rare return threshold <select value={threshold} onChange={e=>{change(+e.target.value);localStorage.days=e.target.value}}>
          {[90,180,360,365,730].map(n=><option key={n} value={n}>{n} days</option>)}</select></label>
        <label><input type="checkbox" checked={auto} onChange={e=>{setAuto(e.target.checked);localStorage.auto=e.target.checked?'on':'off'}}/> Refresh dashboard every 15 minutes</label>
      </section>
      <section><h2>Cache</h2><button onClick={()=>{setCacheMessage('');open('Clear Cache')}}><Trash2/> Clear Cache</button></section>
    </main>}
    {page==='Console'&&<main className="work-page classic-console">
      <header><h1>Console</h1><button disabled={!!pending.length} onClick={refresh}><RefreshCw/> Refresh dashboard</button></header>
      <div role="log">{sources.map(k=><p key={k}>{checked} · {k}: <span className={failed.includes(k)?'bad':''}>{pending.includes(k)?'Loading':failed.includes(k)?'Unavailable':'Loaded'}</span></p>)}</div>
    </main>}
    <div className="bottom">
      <button onClick={()=>{setCacheMessage('');open('Clear Cache')}}><Trash2/> Clear Cache</button>
      <JobTray jobs={jobs} offline={offline} refresh={refreshJobs}
        openCards={()=>{showResults(n=>n+1);navigate('Cosmetics')}}
        openShop={date=>{if(date)openArchive({date});navigate('Item Shop')}}/>
      <label><input type="checkbox" checked={consoleShown} onChange={e=>showConsole(e.target.checked)}/>Show console</label>
    </div>
    {consoleShown&&<div className="logs">{sources.map(k=><div key={k}>{checked} · {k}: {pending.includes(k)?'Loading':failed.includes(k)?'Unavailable':'Loaded'}</div>)}</div>}
    <dialog ref={dialog} className={panel==='Clear Cache'?'classic-dialog cache-confirm':''} aria-label={panel} onClose={()=>open('')} onClick={e=>{if(e.target===dialog.current)dialog.current.close()}}>
      <section><header><h2>{panel==='Clear Cache'?'Clear Cache?':panel}</h2><button title="Close" aria-label="Close" onClick={()=>dialog.current?.close()}><X/></button></header>
      {panel==='Clear Cache'&&(cacheMessage?<p role="status">{cacheMessage}</p>:<>
        <p>Clear the news and cosmetic image caches? Saved exports and settings will be kept.</p>
        <div className="classic-dialog-actions">
          <button className="danger" onClick={clearImages}>Yes, Clear</button><button onClick={()=>dialog.current?.close()}>Cancel</button>
        </div>
      </>)}
      {panel==='Choose a stat'&&<div className="choices">{Object.entries(metrics).map(([key,[label,value,color]])=>
        <button key={key} onClick={()=>pick(key)}>{label}<b style={{color}}>{value??'—'}</b></button>)}
        <button onClick={()=>pick()}>Restore defaults</button></div>}
      {Object.entries(metrics).map(([key,[label,value,color,detail]])=>panel===label&&<div key={key}>
        <h2 style={{color}}>{value?.toLocaleString()}</h2><p>{detail}</p>
        {key==='returns'&&returns?.map(([gap,name],i)=><div key={i} className="row">{name}<span>{gap} days</span></div>)}
      </div>)}
      {panel==='Dynamic paks'&&keys?.paks.map((p,i)=><div className="row" key={i}>{p.name} {p.files>0&&' · '+p.files+' files'}<Key value={p.key}/></div>)}
      {panel==='Epic status'&&services.map(s=><div className="row" key={s.name}>{s.name}<span>{s.status.replaceAll('_',' ')}</span></div>)}
      </section>
    </dialog>
  </div>
}
createRoot(document.getElementById('root')!).render(<App/>)
