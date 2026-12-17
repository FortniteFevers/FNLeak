import {useEffect,useMemo,useRef,useState} from 'react'
import {Activity,Code2,Copy,ExternalLink,LogOut,Pin,RefreshCw,Search,Shirt,UserRound} from 'lucide-react'
import {local} from '../components/media'
import {toast} from '../components/Workspace'
import {EpicChanges} from './EpicChanges'

type State={configured:boolean;signedIn:boolean;name:string;pending:boolean;pollAfter:number}
type Activation={code:string;interval:number;activation:string}
type PublicData={season?:{name:string;end?:string};status?:{services:{name:string;status:string}[];note:string}}
type Profile={level?:number;accountLevel?:number;xp?:number;season?:number;battlePass?:boolean;created?:string;locker:Record<string,number>}
type Wallet={recordedBalance:number;platform?:string}
type Rank={trackguid?:string;rankingType?:string;currentDivision?:number;highestDivision?:number;promotionProgress?:number}
type Track={trackguid?:string;beginTime?:string}
type Owned={id:string;template:string;name:string;category:string;rarity?:string;tier?:string;icon?:string;acquired?:string;favorite:boolean;introduction?:string;set?:string;era?:number}
type Inventory={items:Owned[];catalogLoaded:boolean;source:string}
type Response={data:unknown;status?:number;ms:number}
type AccountReads={profile?:Profile;wallet?:Wallet;platforms?:string[];ranked?:Rank[];tracks?:Track[];errors:Record<string,string>}

const tabs=[['Account',UserRound],['Changes',Activity],['Locker',Shirt],['API Explorer',Code2]] as const
const presets=[
  {label:'Account',items:[['profile','Fortnite profile'],['wallet','Recorded wallet'],['platforms','Linked platforms'],['locker','Locker ownership']]},
  {label:'Competition',items:[['ranked','Rank progress'],['tracks','Active ranked tracks'],['events','Upcoming tournaments'],['past-events','Tournament history']]},
  {label:'Game data',items:[['calendar','Season calendar'],['shop','Storefront summary'],['hotfix','Hotfix manifest']]},
  {label:'Islands',items:[['favorites','Favorite islands'],['history','Recently played islands'],['island-search','Search islands']]},
]
const names=new Map(presets.flatMap(group=>group.items.map(([id,label])=>[id,label] as const)))
const regions=['NAC','NAE','NAW','EU','BR','ASIA','ME','OCE']
const rarityColors:Record<string,string>={common:'#aaa',uncommon:'#65ce79',rare:'#67aafc',epic:'#c387ef',legendary:'#ffb46a',mythic:'#f0d57e',exotic:'#60d7de'}
const rarityRank=Object.keys(rarityColors)
const post=<T,>(action:string,data:object={})=>local<T>('epic/'+action,JSON.stringify(data))
const err=(e:unknown)=>e instanceof Error?e.message:'Epic Data request failed.'
const count=(n?:number)=>typeof n==='number'?n.toLocaleString():'—'
const date=(value?:string)=>value&&!Number.isNaN(Date.parse(value))?new Date(value).toLocaleDateString(undefined,{dateStyle:'medium'}):'—'
function copy(text:string){
  navigator.clipboard.writeText(text).then(()=>toast('Copied')).catch(()=>toast('Could not copy',true))
}

function ActivationDialog({activation,busy,cancel}:{activation:Activation;busy:boolean;cancel:()=>void}){
  const dialog=useRef<HTMLDialogElement>(null)
  const [copyStatus,setCopyStatus]=useState('')
  const [opened,setOpened]=useState(false)
  useEffect(()=>{
    const node=dialog.current
    node?.showModal()
    return ()=>node?.close()
  },[])
  return <dialog ref={dialog} className="epic-login" aria-labelledby="epic-login-title"
    onCancel={e=>{e.preventDefault();if(!busy)cancel()}}>
    <section>
      <h2 id="epic-login-title">Approve this code</h2>
      <code>{activation.code}</code>
      <p role="status">{opened?'Waiting for approval in your browser.':'Open Epic to approve sign-in.'}</p>
      <div className="epic-login-actions">
        <a className="primary" href={activation.activation} target="_blank" rel="noreferrer"
          onClick={()=>setOpened(true)}>Open Activation Page <ExternalLink/></a>
        <button onClick={()=>navigator.clipboard.writeText(activation.code).then(
          ()=>setCopyStatus('Code copied.'),()=>setCopyStatus('Could not copy the code.'))}><Copy/> Copy Code</button>
        <button disabled={busy} onClick={cancel}>Cancel</button>
      </div>
      <small className="epic-login-feedback" role="status">{copyStatus}</small>
    </section>
  </dialog>
}

function division(value?:number){
  if(typeof value!=='number'||value<0)return 'Unranked'
  if(value<15)return ['Bronze','Silver','Gold','Platinum','Diamond'][Math.floor(value/3)]+' '+['I','II','III'][value%3]
  return ['Elite','Champion','Unreal'][value-15]||'Division '+value
}
function rankMode(name?:string){
  return name?.replace(/^ranked-/,'').replace(/^br(?=-|$)/,'Battle Royale').replace(/^zb(?=-|$)/,'Zero Build').replaceAll('-',' ')||'Ranked'
}

function showcase(items:Owned[]){
  const eligible=items.filter(i=>i.icon)
  const newest=[...eligible].filter(i=>typeof i.era==='number').sort((a,b)=>(b.era??0)-(a.era??0)).slice(0,6)
  const rarest=[...eligible].sort((a,b)=>{
    const ra=a.tier?rarityRank.indexOf(a.tier):-1,rb=b.tier?rarityRank.indexOf(b.tier):-1
    return rb-ra||(b.era??0)-(a.era??0)
  }).slice(0,6)
  return {newest,rarest}
}

function CosmeticStrip({items,select}:{items:Owned[];select:(i:Owned)=>void}){
  if(!items.length)return <p className="epic-dim">Nothing to show yet.</p>
  return <div className="epic-strip">{items.map(i=><button type="button" key={i.template} title={i.name} onClick={()=>select(i)}>
    <span className="epic-locker-art" style={{'--item-tier':rarityColors[i.tier||'']||'#777'} as React.CSSProperties}>
      <Shirt aria-hidden="true"/>{i.icon&&<img src={i.icon} alt="" loading="lazy" onError={e=>{e.currentTarget.hidden=true}}/>}
    </span><b>{i.name}</b>
  </button>)}</div>
}

function AccountView({data,publicData,inventory,signedIn,loading,openLocker}:{data?:AccountReads;publicData?:PublicData;inventory?:Inventory;signedIn:boolean;loading:boolean;openLocker:(i:Owned)=>void}){
  const profile=data?.profile
  const active=new Map(data?.tracks?.map(t=>[t.trackguid,t.beginTime||'']))
  const ranks=data?.ranked?.filter(r=>active.has(r.trackguid))
  const {newest,rarest}=useMemo(()=>showcase(inventory?.items||[]),[inventory])
  return <div className="epic-account-view">
    {signedIn&&<>
      {loading&&!data?<div className="skeleton" aria-label="Loading Epic account"/>:<>
        <div className="epic-metrics">
          <div><small>Season level</small><b>{count(profile?.level)}</b></div>
          <div><small>Account level</small><b>{count(profile?.accountLevel)}</b></div>
          <div><small>Owned cosmetics</small><b>{profile?count(Object.values(profile.locker).reduce((sum,n)=>sum+n,0)):'—'}</b></div>
          <div><small>Recorded V-Bucks</small><b>{count(data?.wallet?.recordedBalance)}</b></div>
        </div>
        {inventory?.catalogLoaded&&(newest.length>0||rarest.length>0)&&<div className="epic-account-grid">
          <article className="epic-card"><h2>Newest owned</h2><CosmeticStrip items={newest} select={openLocker}/></article>
          <article className="epic-card"><h2>Rarest owned</h2><CosmeticStrip items={rarest} select={openLocker}/></article>
        </div>}
        <div className="epic-account-grid">
          <article className="epic-card"><h2>Fortnite profile</h2><dl className="epic-lines">
            <div><dt>Profile created</dt><dd>{date(profile?.created)}</dd></div>
            <div><dt>Season XP</dt><dd>{count(profile?.xp)}</dd></div>
            <div><dt>Battle Pass</dt><dd>{typeof profile?.battlePass==='boolean'?(profile.battlePass?'Owned':'Not owned'):'—'}</dd></div>
            <div><dt>Wallet platform</dt><dd>{data?.wallet?.platform?.toUpperCase()||'—'}</dd></div>
            <div><dt>Linked platforms</dt><dd>{data?.platforms?.length?data.platforms.map(p=>p.toUpperCase()).join(', '):data?.platforms?'None':'—'}</dd></div>
          </dl></article>
          <article className="epic-card"><h2>Ranked</h2>
            {ranks?.length?<dl className="epic-lines">{ranks.map((r,i)=><div key={r.trackguid||i}><dt>{rankMode(r.rankingType)}</dt><dd><b>{division(r.currentDivision)}</b><small>Peak {division(r.highestDivision)}</small></dd></div>)}</dl>:
              <p className="epic-dim">{data?.ranked?.length?'No active tracks matched your rank history.':'No active rank records.'}</p>}
            {!!data?.ranked?.length&&<details><summary>Rank history ({data.ranked.length})</summary><dl className="epic-lines">
              {data.ranked.map((r,i)=><div key={r.trackguid||i}><dt>{rankMode(r.rankingType)}</dt><dd>{division(r.currentDivision)}</dd></div>)}
            </dl></details>}
          </article>
        </div>
      </>}
      {!!data&&Object.keys(data.errors).length>0&&<details className="epic-connection"><summary>{Object.keys(data.errors).length} account sources unavailable</summary>
        <dl className="epic-lines">{Object.entries(data.errors).map(([id,error])=><div key={id}><dt>{names.get(id)||id}</dt><dd>{error}</dd></div>)}</dl>
      </details>}
    </>}
    <article className="epic-card epic-services"><header><h2>Fortnite services</h2><small>{publicData?.season?.name}</small></header>
      {publicData?.status?<><p className="epic-dim">{publicData.status.note}</p><dl className="epic-lines">
        {publicData.status.services.map(s=><div key={s.name}><dt>{s.name}</dt><dd className={s.status==='operational'?'good':'bad'}>{s.status.replaceAll('_',' ')}</dd></div>)}
      </dl></>:<p className="epic-dim">Service status unavailable.</p>}
    </article>
  </div>
}

function Locker({inventory,error,loading,refresh,focusTemplate,onFocused}:{inventory?:Inventory;error:string;loading:boolean;refresh:()=>void;focusTemplate?:string;onFocused:()=>void}){
  const [query,search]=useState(''),[category,setCategory]=useState(''),[rarity,setRarity]=useState('')
  const [favorites,setFavorites]=useState(false),[limit,setLimit]=useState(80)
  const [selected,select]=useState<Owned>()
  const items=inventory?.items||[]
  useEffect(()=>{
    if(!focusTemplate||!inventory)return
    const found=inventory.items.find(i=>i.template===focusTemplate)
    if(found){select(found);search('');setCategory('');setRarity('');setFavorites(false)}
    onFocused()
  },[focusTemplate,inventory])
  const categories=useMemo(()=>[...new Set(inventory?.items.map(i=>i.category))].sort(),[inventory])
  const rarities=useMemo(()=>[...new Set(inventory?.items.flatMap(i=>i.rarity?[i.rarity]:[]))].sort(),[inventory])
  const visible=items.filter(i=>(!category||category===i.category)&&(!rarity||rarity===i.rarity)&&(!favorites||i.favorite)&&
    [i.name,i.id,i.set].some(value=>value?.toLowerCase().includes(query.trim().toLowerCase())))
  useEffect(()=>setLimit(80),[query,category,rarity,favorites])
  return <section className="epic-locker">
    <div className="work-tools epic-toolbar">
      <label className="epic-search"><Search aria-hidden="true"/><input type="search" aria-label="Search owned items" placeholder="Search your locker" value={query} onChange={e=>search(e.target.value)}/></label>
      <select aria-label="Locker category" value={category} onChange={e=>setCategory(e.target.value)}><option value="">All categories</option>{categories.map(c=><option key={c}>{c}</option>)}</select>
      {rarities.length>0&&<select aria-label="Locker rarity" value={rarity} onChange={e=>setRarity(e.target.value)}><option value="">All rarities</option>{rarities.map(r=><option key={r}>{r}</option>)}</select>}
      <label><input type="checkbox" checked={favorites} onChange={e=>setFavorites(e.target.checked)}/>Favorites</label>
      <button title="Refresh locker" aria-label="Refresh locker" onClick={refresh} disabled={loading}><RefreshCw/></button>
    </div>
    {inventory&&<small>{count(visible.length)} of {count(items.length)} shown · {inventory.source} · Ownership only{!inventory.catalogLoaded?' · Art and names unavailable':''}</small>}
    {loading&&!inventory&&<div className="skeleton" aria-label="Loading locker"/>}
    {error&&<p className="bad" role="alert">{error}</p>}
    {selected&&<div className="epic-locker-selection"><div><b>{selected.name}</b><small>{[selected.category,selected.rarity,selected.introduction,selected.set].filter(Boolean).join(' · ')}</small></div>
      <button onClick={()=>copy(selected.template)}><Copy/> Copy ID</button></div>}
    <div className="epic-locker-grid">{visible.slice(0,limit).map(i=><button type="button" key={i.template} aria-pressed={selected?.template===i.template} title={i.name} onClick={()=>select(i)}>
      <span className="epic-locker-art" style={{'--item-tier':rarityColors[i.tier||'']||'#777'} as React.CSSProperties}>
        <Shirt aria-hidden="true"/>{i.icon&&<img src={i.icon} alt="" loading="lazy" onError={e=>{e.currentTarget.hidden=true}}/>}
      </span><b>{i.name}</b><small>{i.category}</small>
    </button>)}</div>
    {inventory&&!visible.length&&<p className="work-empty">No matching cosmetics.</p>}
    {visible.length>limit&&<button onClick={()=>setLimit(n=>n+80)}>Show more</button>}
  </section>
}

function JsonNode({name,value,depth=0}:{name:string;value:unknown;depth?:number}){
  const [limit,setLimit]=useState(40)
  const entries=value!==null&&typeof value==='object'?Object.entries(value):null
  if(!entries)return <div className="epic-json-row"><b>{name}</b><code>{JSON.stringify(value)}</code></div>
  return <details open={depth===0?true:undefined}><summary>{name} <small>{Array.isArray(value)?'[':'{'} {entries.length} {Array.isArray(value)?']':'}'}</small></summary>
    <div>{entries.slice(0,limit).map(([key,entry])=><JsonNode key={key} name={key} value={entry} depth={depth+1}/>)}
      {entries.length>limit&&<button onClick={()=>setLimit(n=>n+40)}>Show more</button>}</div>
  </details>
}
function matching(data:unknown,query:string){
  const out:{path:string;value:string}[]=[]
  const needle=query.trim().toLowerCase()
  function visit(value:unknown,path:string){
    if(out.length>=100)return
    if(value!==null&&typeof value==='object'){
      for(const [key,nested] of Object.entries(value)){visit(nested,path+'.'+key);if(out.length>=100)break}
    }else{
      const text=JSON.stringify(value)??''
      if((path+' '+text).toLowerCase().includes(needle))out.push({path,value:text})
    }
  }
  if(needle)visit(data,'$')
  return out
}
function Explorer(){
  const [preset,choose]=useState('profile'),[region,setRegion]=useState('NAC'),[mode,setMode]=useState('Tree')
  const [term,setTerm]=useState('')
  const [query,search]=useState(''),[result,show]=useState<Response>(),[error,fail]=useState(''),[busy,work]=useState(false)
  const [pins,setPins]=useState<string[]>(()=>{
    try{const value=JSON.parse(localStorage.epicPins||'[]');return Array.isArray(value)?value.filter(p=>names.has(p)):[]}
    catch{return []}
  })
  const hits=useMemo(()=>result?matching(result.data,query):[],[result,query])
  const json=useMemo(()=>result?JSON.stringify(result.data,null,2):'',[result])
  function pick(id:string){choose(id);show(undefined);fail('');search('')}
  async function run(){
    work(true);fail('');show(undefined);search('')
    try{show(await post<Response>('explore',{preset,region,query:term}))}
    catch(e){fail(err(e))}
    finally{work(false)}
  }
  function pin(){
    const next=pins.includes(preset)?pins.filter(p=>p!==preset):[...pins,preset]
    setPins(next);localStorage.epicPins=JSON.stringify(next)
  }
  return <section className="epic-explorer">
    <div className="work-tools epic-toolbar">
      <select aria-label="Epic request" disabled={busy} value={preset} onChange={e=>pick(e.target.value)}>
        {pins.length>0&&<optgroup label="Pinned">{pins.map(id=><option key={id} value={id}>{names.get(id)}</option>)}</optgroup>}
        {presets.map(group=><optgroup key={group.label} label={group.label}>{group.items.filter(([id])=>!pins.includes(id)).map(([id,label])=><option key={id} value={id}>{label}</option>)}</optgroup>)}
      </select>
      {(preset==='events'||preset==='past-events')&&<select aria-label="Tournament region" disabled={busy} value={region} onChange={e=>{setRegion(e.target.value);show(undefined);fail('')}}>{regions.map(r=><option key={r}>{r}</option>)}</select>}
      {preset==='island-search'&&<input aria-label="Island search term" placeholder="Island name" maxLength={100} value={term} onChange={e=>setTerm(e.target.value)}/>}
      <button title="Pin request" aria-label="Pin request" aria-pressed={pins.includes(preset)} onClick={pin}><Pin/></button>
      <button className="primary" disabled={busy||preset==='island-search'&&!term.trim()} onClick={run}>{busy?'Running…':'Run Request'}</button>
    </div>
    {error&&<p className="bad" role="alert">{error}</p>}
    {result&&<>
      <div className="work-tools epic-toolbar">
        <small>{result.status?'HTTP '+result.status+' · ':''}{result.ms.toLocaleString()} ms</small>
        <label className="epic-search"><Search aria-hidden="true"/><input type="search" aria-label="Search response" placeholder="Search response" value={query} onChange={e=>search(e.target.value)}/></label>
        <div className="explore-segment" role="group" aria-label="Response display">{['Tree','JSON'].map(m=><button key={m} aria-pressed={mode===m} onClick={()=>{setMode(m);search('')}}>{m}</button>)}</div>
        <button onClick={()=>copy(json)}><Copy/> Copy JSON</button>
      </div>
      {query.trim()?<div className="epic-tree">{hits.map(hit=><div className="epic-json-row" key={hit.path}><b>{hit.path}</b><code>{hit.value}</code></div>)}
        {!hits.length&&<p className="work-empty">No matching fields.</p>}</div>:
        mode==='JSON'?<pre className="epic-response">{json}</pre>:<div className="epic-tree"><JsonNode name="Response" value={result.data}/></div>}
    </>}
  </section>
}

export function EpicData(){
  const [tab,showTab]=useState<typeof tabs[number][0]>('Account')
  const [state,setState]=useState<State>(),[publicData,setPublic]=useState<PublicData>(),[code,setCode]=useState<Activation>()
  const [busy,setBusy]=useState(false),[error,fail]=useState('')
  const [account,setAccount]=useState<AccountReads>(),[checking,setChecking]=useState(false)
  const [inventory,setInventory]=useState<Inventory>(),[lockerError,failLocker]=useState(''),[loadingLocker,setLoadingLocker]=useState(false)
  const [revision,refresh]=useState(0),[lockerRevision,refreshLocker]=useState(0)
  const [focusTemplate,setFocusTemplate]=useState<string>()
  useEffect(()=>{local<State>('epic/state').then(setState).catch(e=>fail(err(e)))},[])
  useEffect(()=>{
    let alive=true
    local<PublicData>('epic/public').then(data=>{if(alive)setPublic(data)}).catch(()=>{})
    return ()=>{alive=false}
  },[revision])
  useEffect(()=>{
    if(!code)return
    let alive=true,timer:number
    async function poll(){
      try{
        const info=await post<State>('poll')
        if(!alive)return
        setState(info)
        if(info.signedIn||!info.pending){setCode(undefined);return}
        timer=window.setTimeout(poll,info.pollAfter*1000)
      }catch(e){if(alive){fail(err(e));setCode(undefined)}}
    }
    timer=window.setTimeout(poll,code.interval*1000)
    return ()=>{alive=false;clearTimeout(timer)}
  },[code])
  useEffect(()=>{
    if(!state?.signedIn)return
    let alive=true
    setChecking(true)
    const read=async <T,>(key:string):Promise<[T|undefined,string|undefined]>=>{
      try{return [await post<T>(key),undefined]}
      catch(e){return [undefined,err(e)]}
    }
    Promise.all([read<Profile>('profile'),read<Wallet>('wallet'),read<string[]>('platforms'),read<Rank[]>('ranked'),read<Track[]>('tracks')])
      .then(([profile,wallet,platforms,ranked,tracks])=>{
        if(!alive)return
        const errors:Record<string,string>={}
        for(const [key,result] of Object.entries({profile,wallet,platforms,ranked,tracks}))if(result[1])errors[key]=result[1]
        setAccount({profile:profile[0],wallet:wallet[0],platforms:platforms[0],ranked:ranked[0],tracks:tracks[0],errors})
        setChecking(false)
      })
    return ()=>{alive=false}
  },[state?.signedIn,revision])
  useEffect(()=>{
    // The Account tab also shows a couple of rows of real locker art, so this loads once
    // after sign-in (and again on an explicit refresh) rather than only when Locker opens.
    if(!state?.signedIn)return
    let alive=true
    setLoadingLocker(true);failLocker('')
    post<Inventory>('inventory').then(data=>{if(alive)setInventory(data)})
      .catch(e=>{if(alive)failLocker(err(e))}).finally(()=>{if(alive)setLoadingLocker(false)})
    return ()=>{alive=false}
  },[state?.signedIn,lockerRevision])
  async function auth(action:'start'|'cancel'|'signout'){
    setBusy(true);fail('')
    if(action!=='start')setCode(undefined)
    try{
      if(action==='start')setCode(await post<Activation>('start'))
      else{
        setState(await post<State>(action))
        if(action==='signout'){showTab('Account');setAccount(undefined);setInventory(undefined);failLocker('')}
      }
    }catch(e){fail(err(e))}
    finally{setBusy(false)}
  }
  return <main className="work-page epic-page">
    <header className="epic-head"><div><h1>Epic Data</h1><small>{state?.signedIn?'Signed in as '+state.name:'Fortnite & Epic Games'}</small></div>
      <div><button aria-label="Refresh Epic data" title="Refresh Epic data" onClick={()=>refresh(n=>n+1)} disabled={checking}><RefreshCw/></button>
        {state?.signedIn?<button disabled={busy} onClick={()=>auth('signout')}><LogOut/> Sign Out</button>:
          state?.pending&&!code?<button disabled={busy} onClick={()=>auth('cancel')}>Cancel Sign-in</button>:
          <button className="primary" disabled={busy||!!code||!state?.configured} onClick={()=>auth('start')}><UserRound/> {busy?'Starting…':code?'Waiting for Epic…':'Sign In'}</button>}</div>
    </header>
    <div className="explore-segment epic-tabs" role="group" aria-label="Epic Data views">
      {tabs.map(([name,Icon])=><button key={name} aria-pressed={tab===name} onClick={()=>showTab(name)}><Icon/> {name}</button>)}
    </div>
    {error&&<p role="alert" className="bad">{error}</p>}
    {code&&<ActivationDialog activation={code} busy={busy} cancel={()=>auth('cancel')}/>}
    <div className="epic-body" key={tab}>
      {!state?.signedIn&&state&&!state.configured&&tab!=='Changes'&&<details className="epic-setup">
        <summary>Sign-in unavailable: Epic client not configured</summary>
        <p>V2 needs an authorized Epic device-flow client. Set <code>FNLEAK_EPIC_CLIENT_ID</code> and <code>FNLEAK_EPIC_CLIENT_SECRET</code> before launch, or use <code>epic.local.ini</code> in the V2 folder. A token from another app does not configure sign-in.</p>
      </details>}
      {tab==='Account'?<AccountView data={account} publicData={publicData} inventory={inventory} signedIn={!!state?.signedIn} loading={checking}
        openLocker={i=>{setFocusTemplate(i.template);showTab('Locker')}}/>:
        tab==='Changes'?<EpicChanges/>:
        !state?.signedIn?<p className="work-empty">Sign in to open {tab}.</p>:
        tab==='Locker'?<Locker inventory={inventory} loading={loadingLocker} error={lockerError} refresh={()=>refreshLocker(n=>n+1)}
          focusTemplate={focusTemplate} onFocused={()=>setFocusTemplate(undefined)}/>:<Explorer/>}
    </div>
  </main>
}
