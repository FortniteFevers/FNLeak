import {useEffect,useLayoutEffect,useMemo,useRef,useState} from 'react'
import {ArrowLeft,CalendarDays,ChevronDown,Copy,FolderOpen,GitCompare,Images,LayoutGrid,ListFilter,MapPin,MoreHorizontal,Search,ShoppingCart,Star,X} from 'lucide-react'
import {copyImage,local} from '../components/media'
import {toast} from '../components/Workspace'
import type {ShopJob} from '../components/Jobs'
import {compareOffers} from './shopCompare'
import {useShopBackdrop} from './shopBackdrop'
import {imageUrl} from '../cosmeticData'

type Item={id:string;name:string;type:string;rarity:string;icon?:string;desc?:string;last_seen?:string;seen_days?:number}
type Offer={offer:string;name:string;img?:string;tileArt?:string;bundle?:boolean;price:number;regular:number;in:string;out:string;items:Item[];width?:number;group?:number;banner?:string;colors?:Record<string,string>}
type Art={token:string;text:string;title?:string;bytes?:number;width?:number;height?:number;revision?:number}
type Layout={date:string;sections:{name:string;background?:string;items:Offer[]}[];exports:Record<string,{token:string;is_new:boolean;leaving:string}>}
type Panel='past'|'compare'|'merge'|'highlights'|'copy'|'wishlist'
const filters=[['all','All'],['new','New'],['leaving','Leaving Today'],['sale','On Sale'],['wish','Wishlist']]
const pretty=(d:string)=>d?new Date(d+'T12:00:00').toLocaleDateString(undefined,{dateStyle:'long'}):''
const report=(e:Error)=>toast(e.message,true)
const post=<T,>(action:string,body:object)=>local<T>('shop/'+action,JSON.stringify(body))
function rows(items:Offer[],grouped:boolean){
  const result:{group:number;used:number;items:Offer[]}[]=[]
  for(const item of items){
    const width=Math.max(1,Math.min(4,item.width||1)),group=grouped?item.group||0:0
    let row=result.find(r=>r.group===group&&r.used+width<=4)
    if(!row){row={group,used:0,items:[]};result.push(row)}
    row.items.push(item);row.used+=width
  }
  return result
}
function countdown(now:number){
  const seconds=86400-Math.floor(now/1000)%86400
  return Math.floor(seconds/3600)+'h '+String(Math.floor(seconds/60)%60).padStart(2,'0')+'m '+String(seconds%60).padStart(2,'0')+'s'
}
function color(value:string|undefined,fallback:string){
  return /^#?[0-9a-f]{6}([0-9a-f]{2})?$/i.test(value||'')?'#'+value!.replace(/^#/,'').slice(0,6):fallback
}
function sectionStyle(section:Layout['sections'][number]){
  const colors=section.items.find(o=>o.colors?.color1)?.colors
  return {
    '--section-top':color(colors?.color1,'#487398'),
    '--section-bottom':color(colors?.color3||colors?.color2,'#315275'),
    '--section-image':section.background?.startsWith('https://')?`url(${JSON.stringify(section.background)})`:undefined,
  } as React.CSSProperties
}
function OfferArtwork({offer, className, lazy=false}:{offer:Offer;className:string;lazy?:boolean}){
  const art=offer.tileArt||offer.img
  return art?<img className={className} src={art} alt="" loading={lazy?'lazy':undefined} onError={e=>{
    if(offer.img&&e.currentTarget.getAttribute('src')!==offer.img)e.currentTarget.src=offer.img
  }}/>:null
}
function OfferTile({offer:o,day,watched,selected,open}:{offer:Offer;day:string;watched:boolean;selected:boolean;open:(event:React.MouseEvent<HTMLButtonElement>)=>void}){
  const badge=o.banner||(o.out&&o.out.slice(0,10)<=day?'Leaving today':o.in===day?'New':o.regular>o.price?(o.regular-o.price).toLocaleString()+' V-Bucks off':'')
  const wide=(o.width||1)>1
  const type=o.items[0]?.type.toLowerCase()
  const featured=/(?:^|\/)featured\.[a-z]+(?:[?#]|$)/i.test(o.img||'')
  const bundle=o.bundle||/\bbundle\b/i.test(o.name)
  const raised=bundle||type==='outfit'||type==='skin'||
    (featured&&(type==='back bling'||type==='pickaxe'))
  return <button className={'shop-tile'+(wide?' wide-offer':'')+(wide&&bundle?' wide-bundle':'')+(raised?'':' contained-art')+(watched?' watched':'')} title={o.name} onClick={open} aria-expanded={selected}
      style={{gridColumn:'span '+Math.max(1,Math.min(4,o.width||1)),'--offer-top':color(o.colors?.color1,'#49678d'),'--offer-mid':color(o.colors?.color3,'#345171'),'--offer-bottom':color(o.colors?.textBackgroundColor||o.colors?.color2,'#1b2d44')} as React.CSSProperties}>
    <span className="shop-art-frame"><OfferArtwork offer={o} className="shop-offer-art" lazy/></span>
    <span className="shop-tile-label">
      {badge&&<small className="shop-badge">{badge}</small>}
      <strong>{o.name}</strong>
      <span className="shop-price">
        <span className="shop-price-current"><img src="/vbucks.png" alt="V-Bucks"/> {o.price.toLocaleString()}</span>
        {o.regular>o.price&&<del>{o.regular.toLocaleString()}</del>}
      </span>
    </span>
  </button>
}
export function Shop({active,job,acceptJob,showArchive}:{active:boolean;job?:ShopJob;acceptJob:(job:ShopJob)=>void;showArchive?:{date:string}}){
  const [source,load]=useState<string>(),[dates,setDates]=useState<string[]>([]),[view,show]=useState<Layout>()
  const [mode,setMode]=useState('tiles'),[filter,pick]=useState('all'),[query,search]=useState('')
  const [compare,setCompare]=useState(''),[baseline,setBaseline]=useState<Layout>()
  const [change,setChange]=useState<'added'|'removed'|'repriced'>('added')
  const [compareError,setCompareError]=useState('')
  const shopScroll=useRef<HTMLDivElement>(null)
  const [wish,setWish]=useState<Record<string,Item>>({}),[selected,select]=useState<{offer:Offer;section:string}>()
  const currentTile=useRef<HTMLButtonElement>(null)
  const tileOffset=useRef<number|undefined>(undefined)
  useLayoutEffect(()=>{
    const scroll=shopScroll.current,tile=currentTile.current
    if(scroll&&tile&&scroll.contains(tile)&&tileOffset.current!==undefined){
      scroll.scrollTop+=tile.getBoundingClientRect().top-tileOffset.current
    }
    tileOffset.current=undefined
  },[selected])
  const [revision,refresh]=useState(0),[error,fail]=useState(''),[loading,setLoading]=useState(false)
  const [starting,start]=useState(false),[now,setNow]=useState(Date.now),[started,setStarted]=useState(0)
  const [copyStatus,setCopyStatus]=useState('')
  const [panel,open]=useState<Panel>(),[menu,setMenu]=useState(false),[past,setPast]=useState('')
  const [art,setArt]=useState<Art>(),[working,work]=useState(false),[exportError,exportFail]=useState('')
  const [kind,setKind]=useState('new'),[style,setStyle]=useState('columns'),[columns,setColumns]=useState(6),[quality,setQuality]=useState(92)
  const [days,setDays]=useState(Number(localStorage.days)||360),[code,setCode]=useState(localStorage.shopCode||'')
  const dialog=useRef<HTMLDialogElement>(null)
  const requestId=useRef(0)
  const running=starting||job?.state==='running'
  const today=new Date(now).toISOString().slice(0,10)
  const day=source==='live'?'':source||''
  const savedToday=dates.includes(today)
  const all=view?.sections.flatMap(s=>s.items)||[]
  const inShop=new Set(all.flatMap(o=>o.items.map(i=>i.id)))
  const watchedHere=Object.keys(wish).filter(id=>inShop.has(id)).length
  const syncWish=()=>local<Record<string,Item>>('shop/wishlist').then(setWish).catch(report)
  function wishlistChanged(){
    syncWish()
    window.dispatchEvent(new Event('shop-wishlist-changed'))
  }
  useEffect(()=>{if(active){local<string[]>('shop/archives').then(setDates).catch(report);syncWish()}},[active,revision])
  useEffect(()=>{
    if(!active)return
    const timer=setInterval(()=>setNow(Date.now()),1000)
    return ()=>clearInterval(timer)
  },[active])
  useEffect(()=>{
    let alive=true
    show(undefined);fail('');setLoading(!!source)
    if(source)local<Layout>('shop/view'+(day?'/'+day:'')).then(v=>{if(alive)show(v)})
      .catch(()=>{if(alive)fail('Could not load the shop.')}).finally(()=>{if(alive)setLoading(false)})
    return ()=>{alive=false}
  },[source,revision])
  useEffect(()=>{
    let alive=true
    setBaseline(undefined);setCompareError('')
    if(compare)local<Layout>('shop/view/'+compare)
      .then(v=>{if(alive)setBaseline(v)}).catch(()=>{if(alive)setCompareError('Could not load the comparison date.')})
    return ()=>{alive=false}
  },[compare])
  const observed=useRef<string|undefined>(undefined)
  useEffect(()=>{
    if(job?.state==='running')observed.current=job.id
    else if(job&&observed.current===job.id){
      observed.current=undefined
      if(job.date){load(job.date);refresh(n=>n+1)}
      else if(job.state==='error')fail(job.stage||'Could not generate the shop.')
    }
  },[job?.id,job?.state,job?.date])
  useEffect(()=>{
    if(showArchive){chooseShop(showArchive.date);refresh(n=>n+1)}
  },[showArchive])
  useEffect(()=>{if(panel&&!dialog.current?.open)dialog.current?.showModal()},[panel])
  useEffect(()=>{
    if(panel!=='merge'&&panel!=='highlights')return
    const id=++requestId.current
    setArt(undefined);exportFail('');work(true)
    const timer=window.setTimeout(()=>{
      post<Art>('export',{date:day,kind:panel==='merge'?style:kind,columns,quality,days,code})
        .then(result=>{if(id===requestId.current)setArt(result)})
        .catch(e=>{if(id===requestId.current)exportFail(e.message)})
        .finally(()=>{if(id===requestId.current)work(false)})
    },350)
    return ()=>{clearTimeout(timer);requestId.current++}
  },[panel,day,kind,style,columns,quality,days,code])
  function startShop(force:boolean){
    setMenu(false);start(true);setStarted(Date.now());fail('')
    post<ShopJob>('generate',{force}).then(next=>{observed.current=next.id;acceptJob(next)}).catch(e=>fail(e.message)).finally(()=>start(false))
  }
  function chooseShop(id:string){
    setMenu(false);select(undefined);load(id);pick('all');search('');setCompare('')
    dialog.current?.close()
  }
  function showPanel(next:Panel){setMenu(false);open(next)}
  function match(section:string,o:Offer){
    const hay=[section,o.name,...o.items.flatMap(i=>[i.name,i.type])].join(' ').toLowerCase()
    if(!hay.includes(query.trim().toLowerCase()))return false
    if(filter==='new')return o.in===view?.date
    if(filter==='leaving')return !!o.out&&o.out.slice(0,10)<=view!.date
    if(filter==='sale')return o.regular>o.price
    if(filter==='wish')return o.items.some(i=>i.id in wish)
    return true
  }
  const visible=view?.sections.map(s=>({...s,style:sectionStyle(s),items:s.items.filter(o=>match(s.name,o))})).filter(s=>s.items.length)||[]
  const changes=useMemo(()=>view&&baseline?.date===compare?compareOffers(view.sections,baseline.sections):undefined,[view,baseline,compare])
  const imagesMode=!!day&&mode==='images'
  useShopBackdrop(shopScroll,JSON.stringify([active,view?.date,running,imagesMode,compare,visible.map(s=>s.name)]))
  function jumpSection(name:string){
    const scroll=shopScroll.current
    const section=Array.from(scroll?.querySelectorAll('section[data-shop-section]')||[]).find(el=>(el as HTMLElement).dataset.shopSection===name)
    if(scroll&&section)scroll.scrollTop+=section.getBoundingClientRect().top-scroll.getBoundingClientRect().top
  }
  const eta=job?.progress&&started?Math.max(1,Math.ceil((now-started)/1000*(1/job.progress-1))):0
  const archiveImages=Object.entries(view?.exports||{}).filter(([name])=>!name.toLowerCase().includes('jam track'))
  function copyActions(){
    if(!art)return null
    const url=imageUrl(art.token)+(art.revision?'?v='+art.revision:'')
    return <><textarea aria-label="Post text" value={art.text} onChange={e=>setArt({...art,text:e.target.value})}/>
      <div className="work-tools">
        <button onClick={()=>navigator.clipboard.writeText(art.text).then(()=>toast('Text copied')).catch(report)}>Copy Post Text</button>
        <button className="primary" onClick={()=>copyImage(url).then(()=>toast('Image copied')).catch(report)}>Copy Image</button>
        <button onClick={()=>local('cards/open',JSON.stringify({token:art.token})).catch(report)}>Open Image</button>
      </div></>
  }
  const comparisonDates=dates.filter(d=>d!==view?.date)
  const titles={past:'Load Past Shop',compare:'Compare Shop Dates',merge:'Merge All',highlights:'New, Returns & Leaving',copy:'Copy Post',wishlist:'Wishlist'}
  return <main className="work-page shop-page">
    <header className="shop-page-head"><div className="shop-heading"><h1>Item Shop</h1>
      {view&&<p><b>{pretty(view.date)}</b><span>{all.length} offers</span>{!day&&<span className="shop-clock">Resets in {countdown(now)}</span>}</p>}
    </div><div className="shop-head-actions">
      {compare?<button onClick={()=>setCompare('')}><ArrowLeft/> Back to shop</button>:!!day&&view&&<div className="shop-view-switch" role="group" aria-label="Shop view">
        <button aria-label="Tiles" title="Tiles" aria-pressed={mode==='tiles'} onClick={()=>{setMode('tiles');select(undefined)}}><LayoutGrid/></button>
        <button aria-label="Images" title="Images" aria-pressed={mode==='images'} onClick={()=>{setMode('images');select(undefined)}}><Images/></button>
      </div>}
      <div className="shop-more" onBlur={e=>{if(!e.currentTarget.contains(e.relatedTarget))setMenu(false)}}>
        <button className="shop-icon-action" aria-label="Shop actions" title="Shop actions" aria-expanded={menu} onClick={()=>setMenu(!menu)}><MoreHorizontal/></button>
        {menu&&<div className="shop-menu" onKeyDown={e=>{if(e.key==='Escape')setMenu(false)}}>
          <button onClick={()=>chooseShop('live')}><ShoppingCart/> Browse Live Shop</button>
          <button onClick={()=>{setPast(dates[0]||'');showPanel('past')}}><CalendarDays/> Load Past Shop</button>
          {view&&comparisonDates.length>0&&<button onClick={()=>{setPast(compare||comparisonDates[0]);showPanel('compare')}}><GitCompare/> Compare Dates</button>}
          <div className="shop-menu-rule"/>
          <button disabled={running} onClick={()=>startShop(savedToday)}>{savedToday?"Generate Again":"Generate Today's Shop"}</button>
          {!!day&&view&&<><button disabled={running} onClick={()=>showPanel('highlights')}>Highlights</button><button disabled={running} onClick={()=>showPanel('merge')}>Merge All</button></>}
          <button onClick={()=>{setMenu(false);post('open',{date:day}).catch(report)}}><FolderOpen/> Open Folder</button>
        </div>}
      </div>
    </div></header>
    {error&&<p role="alert" className="bad">{error}</p>}
    {running?<section className="shop-start"><h2>Generating Item Shop</h2><progress max={1} value={job?.progress}/><p role="status">{job?.stage||'Starting…'}{eta?' · About '+eta+' seconds remaining':''}</p></section>:
    loading?<div className="skeleton" aria-label="Loading shop"/>:
    !view?<section className="shop-start">
      <ShoppingCart size={42}/><h2>{savedToday?"Today's shop is ready to view":"No shop loaded yet"}</h2>
      {savedToday&&<button className="primary" onClick={()=>chooseShop(today)}>View Today's Shop · {pretty(today)}</button>}
      <button className={savedToday?'':'primary'} onClick={()=>startShop(savedToday)}>{savedToday?'Generate Again':"Generate Today's Shop"}</button>
      {dates.find(d=>d!==today)&&<button onClick={()=>chooseShop(dates.find(d=>d!==today)!)}>Open Last Saved · {pretty(dates.find(d=>d!==today)!)}</button>}
      <small>Shop resets in {countdown(now)}</small>
    </section>:<div className="shop-content">
      {!compare&&<div className="shop-toolbar" role="group" aria-label="Browse shop">
        {!imagesMode&&<>
          <label className="shop-search"><Search aria-hidden="true"/><input type="search" aria-label="Search this shop" placeholder="Search shop" value={query} onChange={e=>search(e.target.value)}/></label>
          <label className="shop-select"><ListFilter aria-hidden="true"/><select aria-label="Offer filter" value={filter} onChange={e=>pick(e.target.value)}>
            {filters.map(([id,label])=><option key={id} value={id}>{id==='all'?'All offers':label}</option>)}
          </select><ChevronDown aria-hidden="true"/></label>
        </>}
        <label className="shop-select shop-jump"><MapPin aria-hidden="true"/><select aria-label="Jump to section" value="" onChange={e=>jumpSection(e.target.value)}>
          <option value="" disabled>Jump to section</option>{(imagesMode?archiveImages.map(([name])=>name):visible.map(s=>s.name)).map(name=><option key={name}>{name}</option>)}
        </select><ChevronDown aria-hidden="true"/></label>
        {!imagesMode&&<button className="shop-wishlist" aria-label={`Wishlist, ${watchedHere} in shop`} title="Wishlist" onClick={()=>showPanel('wishlist')}><Star/> {watchedHere}</button>}
      </div>}
      {compare?<div className="shop-compare">
        <div className="work-tools">{(['added','removed','repriced'] as const).map(key=><button key={key} aria-pressed={change===key} onClick={()=>setChange(key)}>
          {key[0].toUpperCase()+key.slice(1)}{changes?' · '+changes[key].length:''}
        </button>)}<small>{pretty(compare)} → {pretty(view.date)}</small></div>
        {changes?<div className="shop-scroll" role="region" aria-label="Shop differences" tabIndex={0}>
          {changes[change].length?<table><thead><tr><th>Offer</th><th>Section</th>{change==='repriced'&&<th>Previous</th>}<th>{change==='removed'?'Last price':'Price'}</th></tr></thead>
          <tbody>{changes[change].map(row=><tr key={row.key}><td>{row.offer.name}</td><td>{row.section}</td>
            {row.before!==undefined&&<td>{row.before.toLocaleString()} V-Bucks</td>}<td>{row.offer.price.toLocaleString()} V-Bucks</td></tr>)}</tbody></table>:<p className="work-empty">No {change} offers.</p>}
        </div>:<p role="status">{compareError||'Loading comparison…'}</p>}
      </div>:imagesMode?<div key={view.date+'-images'} className="shop-scroll" ref={shopScroll} role="region" aria-label="Shop section images" tabIndex={0}><div className="shop-images">{archiveImages.map(([name,img])=><section key={name} data-shop-section={name}>
        <header><h2>{name}</h2><small>{[img.is_new?'New':'',img.leaving].filter(Boolean).join(' · ')}</small>
          <button onClick={()=>{setArt({token:img.token,title:name,text:[name+' | Fortnite Item Shop',pretty(view.date),img.is_new?'New':'',img.leaving,'#Fortnite #FNLeak'].filter(Boolean).join('\n')});showPanel('copy')}}><Copy/> Copy</button>
        </header><img loading="lazy" src={imageUrl(img.token)+'?v='+revision} alt={name}/>
      </section>)}{!archiveImages.length&&<p>No section images found.</p>}</div></div>:<>
        <div className={"shop-browse"+(selected?" with-detail":"")}>
        {visible.length?<div key={view.date+'-tiles'} className="shop-tile-viewport">
          <div className="shop-backdrops" aria-hidden="true">{visible.map(s=><div key={s.name} className="shop-backdrop" style={s.style}/>)}</div>
          <div className="shop-scroll shop-tile-scroll" ref={shopScroll} role="region" aria-label="Shop offers" tabIndex={0}><div className="shop-lanes">{visible.map(s=><section key={s.name} className="shop-section-scene" data-shop-section={s.name}><div className="shop-section-offers">
          <h2>{s.name}</h2>{rows(s.items,filter==='all'&&!query.trim()).map((r,i)=><div className="shop-row" key={i}>
          {r.items.map((o,j)=><OfferTile key={o.offer||j} offer={o} day={view.date} watched={o.items.some(c=>c.id in wish)} selected={selected?.offer===o} open={event=>{
            currentTile.current=event.currentTarget
            tileOffset.current=event.currentTarget.getBoundingClientRect().top
            select(selected?.offer===o?undefined:{offer:o,section:s.name})
          }}/>)}</div>)}
        </div></section>)}</div></div></div>:<p className="work-empty">No matching offers.</p>}
        {selected&&<section className="shop-inspector" aria-label="Offer details">
          <header><h2>{selected.offer.name}</h2><button aria-label="Close offer details" title="Close offer details" onClick={()=>{
            tileOffset.current=currentTile.current?.getBoundingClientRect().top
            select(undefined)
          }}><X/></button></header>
          <OfferArtwork key={selected.offer.offer||selected.offer.name} offer={selected.offer} className="shop-inspector-art"/>
          <p><b>{selected.offer.price.toLocaleString()} V-Bucks</b>{selected.offer.regular>selected.offer.price&&<> · <del>{selected.offer.regular.toLocaleString()}</del></>}</p>
          <small>{selected.section}{selected.offer.out?' · Leaves '+pretty(selected.offer.out.slice(0,10)):''}</small>
          <div className="shop-detail-list">{selected.offer.items.map(c=><div key={c.id}>{c.icon&&<img src={c.icon} alt=""/>}<span><b>{c.name||c.id}</b>
            <small>{c.type} · {c.rarity}{c.last_seen?' · Last seen '+pretty(c.last_seen):''}</small>{c.desc&&<small>{c.desc}</small>}</span>
            {!!day&&<button title={c.id in wish?'Remove from wishlist':'Add to wishlist'} aria-pressed={c.id in wish} onClick={()=>post('watch',{date:day,id:c.id}).then(wishlistChanged).catch(report)}><Star/></button>}
          </div>)}</div>
        </section>}
        </div>
      </>}
    </div>}
    <dialog ref={dialog} aria-label={panel?titles[panel]:undefined} className={'shop-dialog '+(panel==='merge'||panel==='highlights'?'wide':panel==='past'||panel==='compare'?'classic-dialog past-shop-dialog':panel==='copy'?'classic-dialog copy-post-dialog':'')}
      onClose={()=>{open(undefined);setArt(undefined);setCopyStatus('')}} onClick={e=>{if(e.target===dialog.current)dialog.current.close()}}>
      {panel&&<section><header><h2>{panel==='copy'?art?.title:panel==='past'&&dates.length?'Select a date to load':titles[panel]}</h2>{panel!=='copy'&&<button aria-label="Close" onClick={()=>dialog.current?.close()}><X/></button>}</header>
        {panel==='past'&&(dates.length?<form className="past-shop-form" onSubmit={e=>{e.preventDefault();chooseShop(past||dates[0])}}>
          <select aria-label="Saved shop date" value={past||dates[0]} onChange={e=>setPast(e.target.value)}>
          {dates.map(d=><option key={d} value={d}>{d}</option>)}</select><button className="primary" type="submit">Load</button></form>:<p>No saved shops yet.</p>)}
        {panel==='compare'&&<form className="past-shop-form" onSubmit={e=>{e.preventDefault();setCompare(past);setChange('added');select(undefined);dialog.current?.close()}}>
          <select aria-label="Compare with saved date" value={past} onChange={e=>setPast(e.target.value)}>
            {comparisonDates.map(d=><option key={d} value={d}>{pretty(d)}</option>)}
          </select><button className="primary" type="submit">Compare</button>
        </form>}
        {panel==='wishlist'&&<div className="shop-detail-list">{Object.entries(wish).sort(([a],[b])=>Number(inShop.has(b))-Number(inShop.has(a))).map(([id,c])=><div key={id}>
          {c.icon&&<img src={c.icon} alt=""/>}<span><b>{c.name||id}</b><small>{c.type} · {c.rarity}{inShop.has(id)?' · In shop':''}</small></span>
          <button onClick={()=>post('unwatch',{id}).then(wishlistChanged).catch(report)}>Remove</button>
        </div>)}{!Object.keys(wish).length&&<p>Your wishlist is empty.</p>}</div>}
        {panel==='copy'&&art&&<>
          <textarea aria-label="Post text" value={art.text} readOnly/>
          <div className="classic-dialog-actions">
            <button onClick={()=>navigator.clipboard.writeText(art.text).then(()=>setCopyStatus('Text copied')).catch(()=>setCopyStatus('Could not copy text'))}>Copy Text</button>
            <button onClick={()=>copyImage(imageUrl(art.token)+'?v='+revision).then(()=>setCopyStatus('Image copied')).catch(()=>setCopyStatus('Could not copy image'))}>Copy Image</button>
            <button onClick={()=>dialog.current?.close()}>Close</button>
          </div><small role="status" className="copy-post-status">{copyStatus}</small>
        </>}
        {(panel==='merge'||panel==='highlights')&&<div className="shop-dialog-grid">
          <div className="shop-preview">{art?<img src={imageUrl(art.token)+'?v='+art.revision} alt="Export preview"/>:<p role="status">{working?'Building preview…':exportError}</p>}</div>
          <div className="shop-export-controls"><p>{pretty(view?.date||'')}</p>
            {panel==='merge'?<>
              <div className="work-tools">{['columns','stacked'].map(s=><button key={s} aria-pressed={style===s} onClick={()=>setStyle(s)}>{s==='columns'?'Columns':'Stacked'}</button>)}</div>
              {style==='columns'&&<label>Columns <input type="range" min="2" max="8" value={columns} onChange={e=>setColumns(+e.target.value)}/>{columns}</label>}
            </>:<>
              <div className="work-tools">{[['new','New Items'],['returns','Rare Returns'],['leaving','Leaving Today']].map(([k,label])=><button key={k} aria-pressed={kind===k} onClick={()=>setKind(k)}>{label}</button>)}</div>
              {kind==='returns'&&<label>Days away <input type="number" min="1" max="3650" value={days} onChange={e=>setDays(+e.target.value)}/></label>}
            </>}
            <label>Quality <input type="range" min="20" max="95" value={quality} onChange={e=>setQuality(+e.target.value)}/>{quality}</label>
            <label>Creator Code <input maxLength={32} value={code} onChange={e=>{setCode(e.target.value);localStorage.shopCode=e.target.value}}/></label>
            {art&&<small>{art.width} × {art.height} · {((art.bytes||0)/1048576).toFixed(1)} MB</small>}{copyActions()}
          </div>
        </div>}
      </section>}
    </dialog>
  </main>
}
