import {useEffect,useMemo,useRef,useState} from 'react'
import {Bomb,BowArrow,Copy,Crosshair,Download,LayoutGrid,List,PillBottle,RefreshCw,Search,Share2,Shuffle,SlidersHorizontal,Sword,Wrench,X} from 'lucide-react'
import {copyImage,local} from '../components/media'
import {toast} from '../components/Workspace'
import {imageUrl,request} from '../cosmeticData'

type Source={id:string;name:string;chance:number|null}
type Variant={id:string;displayName:string;rarity:string;category:string;description:string;ammoType:string;images?:{icon?:string;large?:string};stats:Record<string,number|null>;sources?:Source[]}
type Weapon={name:string;category:string;rarities:string[];best:Record<string,Variant>;variants:Variant[];search:string;preferredRarity?:string;loot?:string}
type LootRow={group:Weapon;variant:Variant}
type Catalog={source:string;poolLive:boolean|null;checked:number;categories:[string,string][];groups:Weapon[];scales:Record<string,Record<string,number>>}
type Options={scopes:[string,string][];presets:Record<string,Record<string,number>>;rarities:string[];slots:string[]}
type Result={id:string;items:(Variant|null)[]}
type Card={token:string;text:string}
const fields=[['damagePerShot','Damage'],['dps','DPS'],['firingRate','Fire rate'],['clipSize','Magazine'],['reloadTime','Reload']]
const atGlance=[['damagePerShot','DMG'],['dps','DPS'],['clipSize','MAG'],['reloadTime','RELOAD']]
const categoryTitles:Record<string,string>={'assault-rifle':'Assault Rifles',shotgun:'Shotguns',smg:'SMGs',pistol:'Pistols',marksman:'Marksman Rifles',sniper:'Sniper Rifles',bow:'Bows',explosive:'Explosives',melee:'Melee',consumable:'Consumables',utility:'Utility'}
const tones:Record<string,[string,string]>={common:['#4a4a4a','#a0a0a0'],uncommon:['#265c18','#60d74a'],rare:['#163a6e','#62a8ff'],epic:['#4a1a72','#be80ff'],legendary:['#7a4010','#f6a758'],mythic:['#7a6900','#efd35b'],exotic:['#0c5563','#49dcef'],infinite:['#542668','#f384de']}
const tone=(r:string)=>tones[r]||['#3c4055','#c3bafb']
const title=(r:string)=>r.charAt(0).toUpperCase()+r.slice(1)
const post=<T,>(action:string,data:object)=>local<T>('weapons/'+action,JSON.stringify(data))
const report=(e:Error)=>toast(e.message,true)
const copy=(text:string)=>navigator.clipboard.writeText(text).then(()=>toast('Copied')).catch(report)
const categoryIcons:Record<string,typeof Crosshair>={consumable:PillBottle,utility:Wrench,explosive:Bomb,melee:Sword,bow:BowArrow}

function Art({variant:v,large=false}:{variant:Variant;large?:boolean}){
  const [failed,setFailed]=useState<string[]>([])
  const urls=large?[v.images?.large,v.images?.icon]:[v.images?.icon,v.images?.large]
  const url=urls.find(src=>src&&!failed.includes(src))
  const Glyph=categoryIcons[v.category]||Crosshair
  return <div className="weapon-art">
    {url?<img key={url} loading={large?'eager':'lazy'} src={url} alt="" onError={()=>setFailed(old=>[...old,url])}/>:
      <Glyph className="weapon-art-fallback" aria-hidden="true" strokeWidth={1.4}/>}
  </div>
}
function statText(key:string,n?:number|null,short=false){
  if(n==null||key==='headshot'&&!n)return '—'
  if(key==='clipSize'&&n>=9999)return short?'∞':'Unlimited'
  if(key==='reloadTime')return n.toFixed(2)+'s'
  if(key==='firingRate')return n+' /s'
  if(key==='headshot')return '×'+n
  return n.toLocaleString(undefined,{maximumFractionDigits:1})
}
function chanceText(chance:number){
  return chance>0&&chance<.001?'<0.1%':chance.toLocaleString(undefined,{style:'percent',maximumFractionDigits:chance<.01?2:1})
}
function Sources({sources,compact=false}:{sources:Source[];compact?:boolean}){
  const order=['chests','floor-loot']
  const shown=[...sources].sort((a,b)=>(order.includes(a.id)?order.indexOf(a.id):2)-(order.includes(b.id)?order.indexOf(b.id):2))
  return <dl className="weapon-sources">{(compact?shown.slice(0,2):shown).map(s=><div key={s.id}>
    <dt>{s.name}</dt>{s.chance!==null&&<dd>{chanceText(s.chance)}</dd>}
  </div>)}</dl>
}
function Rarity({group,variant,onChange}:{group:Weapon;variant:Variant;onChange:(r:string)=>void}){
  return <div className="weapon-rarity">
    <span style={{color:tone(variant.rarity)[1]}}>{title(variant.rarity)}</span>
    {group.rarities.length>1&&<div className="weapon-swatches" role="group" aria-label={group.name+' rarity'}>
      {group.rarities.map(r=><button key={r} title={title(r)} aria-label={title(r)} aria-pressed={r===variant.rarity}
        style={{'--swatch':tone(r)[1]} as React.CSSProperties} onClick={()=>onChange(r)}/>)}
    </div>}
  </div>
}
function WeaponTile({row,active,open,change}:{row:LootRow;active:boolean;open:()=>void;change:(r:string)=>void}){
  const {group,variant}=row
  const stats=atGlance.filter(([key])=>variant.stats[key]!=null)
  return <article className={'weapon-tile'+(active?' selected':'')}>
    <button className="weapon-card-hit" aria-label={group.name} aria-pressed={active} onClick={open}/>
    <Art key={variant.id+variant.rarity} variant={variant}/>
    <div className="weapon-tile-content">
      <h3>{group.name}</h3>
      <Rarity group={group} variant={variant} onChange={change}/>
      {stats.length?<dl className="weapon-at-glance">{stats.map(([key,label])=><div key={key}><dt>{label}</dt><dd>{statText(key,variant.stats[key],true)}</dd></div>)}</dl>:
        variant.description&&<p>{variant.description}</p>}
      {!!variant.sources?.length&&<Sources sources={variant.sources} compact/>}
    </div>
  </article>
}
function WeaponStats({group,variant,groups}:{group:Weapon;variant:Variant;groups:Weapon[]}){
  const stats=variant.stats
  const peers=groups.filter(g=>g.category===group.category&&g.best[variant.rarity]).map(g=>g===group?variant:g.best[variant.rarity])
  const labels=[...fields,['structureDamage','Structures'],['headshot','Headshot multiplier']]
  const hasStats=labels.some(([key])=>stats[key]!=null)
  if(!hasStats)return null
  const headlines=[['damagePerShot','Damage',stats.headDamage!=null?statText('headDamage',stats.headDamage)+' headshot':''],
    ['dps','DPS',stats.firingRate?statText('firingRate',stats.firingRate):'']].filter(([key])=>stats[key]!=null)
  return <section className="weapon-detail-stats" aria-label="Weapon stats">
    {!!headlines.length&&<dl className="weapon-metrics">{headlines.map(([key,label,note])=><div key={key}>
      <dt>{label}</dt><dd>{statText(key,stats[key])}</dd>{note&&<small>{note}</small>}
    </div>)}</dl>}
    <dl className="weapon-detail-values">{[['clipSize','Magazine'],['reloadTime','Reload'],['structureDamage','Structures'],['headshot','Headshot multiplier']].filter(([key])=>stats[key]!=null).map(([key,label])=>
      <div key={key}><dt>{label}</dt><dd>{statText(key,stats[key])}</dd></div>)}</dl>
    {peers.length>1&&<div className="weapon-ranks">
      <h3>Class comparison</h3><small>{title(variant.rarity)} variants</small>
      <dl>{fields.flatMap(([key,label])=>{
        const value=stats[key]
        const values=peers.flatMap(p=>typeof p.stats[key]==='number'?[p.stats[key]]:[])
        if(value==null||values.length<2)return []
        const rank=1+values.filter(v=>key==='reloadTime'?v<value:v>value).length
        return [<div key={key}><dt>{label}</dt><dd>{statText(key,value)} <small>#{rank} of {values.length}</small></dd></div>]
      })}</dl>
    </div>}
  </section>
}

function LootTools({options,scope,showAll,ready}:{options:Options;scope:string;showAll:boolean;ready:boolean}){
  const [tool,setTool]=useState('Loot Simulator'),[preset,setPreset]=useState(Object.keys(options.presets)[0])
  const [weights,setWeights]=useState(options.presets[preset]),[count,setCount]=useState(10)
  const [simulation,setSimulation]=useState<Result>(),[loadout,setLoadout]=useState<Result>()
  const [pending,work]=useState(false)
  const current=tool==='Loot Simulator'?simulation:loadout
  async function roll(slot?:number){
    work(true)
    try{
      if(tool==='Loot Simulator')setSimulation(await post<Result>('simulate',{scope,showAll,count,weights}))
      else setLoadout(await post<Result>('loadout',{scope,showAll,slot,previous:loadout?.id}))
    }catch(e){report(e as Error)}
    finally{work(false)}
  }
  async function save(format:string){
    if(!current)return
    work(true)
    try{
      const file=await post<{token:string;name:string}>('export',{id:current.id,format})
      toast('Saved '+file.name)
      await request('open',{token:file.token})
    }catch(e){report(e as Error)}
    finally{work(false)}
  }
  return <>
    <div className="work-tools">{['Loot Simulator','Random Loadout'].map(t=><button key={t} disabled={pending} aria-pressed={tool===t} onClick={()=>setTool(t)}>{t}</button>)}</div>
    {tool==='Loot Simulator'&&<section className="weapon-weights">
      <div className="work-tools">
        <label>Container <select value={preset} onChange={e=>{setPreset(e.target.value);setWeights(options.presets[e.target.value])}}>
          {Object.keys(options.presets).map(p=><option key={p}>{p}</option>)}<option>Custom</option>
        </select></label>
        <label>Drops <input type="number" value={count} min="1" max="100" onChange={e=>setCount(Math.max(1,Math.min(100,+e.target.value)))}/></label>
      </div>
      <div className="weapon-weight-grid">{Object.keys(options.presets[Object.keys(options.presets)[0]]).map(r=><label key={r}>{title(r)} <small>{weights?.[r]||0}</small>
        <input type="range" min="0" max="100" value={weights?.[r]||0} onChange={e=>{setPreset('Custom');setWeights({...weights,[r]:+e.target.value})}}/>
      </label>)}</div>
    </section>}
    <div className="work-tools">
      <button className="primary" disabled={!ready||pending} onClick={()=>roll()}><Shuffle/> {tool==='Loot Simulator'?'Simulate drops':'Roll loadout'}</button>
      {!!current&&<><button disabled={pending} onClick={()=>save('png')}><Download/> Export image</button>
        {tool==='Loot Simulator'&&<button disabled={pending} onClick={()=>save('csv')}><Download/> Export CSV</button>}</>}
      {pending&&<small role="status">Working…</small>}
    </div>
    {!!current&&<div className="weapon-rolls">{current.items.map((v,i)=><article key={i}>
      {tool==='Random Loadout'&&<small>{options.slots[i]}</small>}
      {v?<><Art variant={v}/><b>{v.displayName}</b><small>{title(v.rarity)}</small></>:<span className="weapon-empty-slot">No eligible item</span>}
      {tool==='Random Loadout'&&<button title="Reroll slot" aria-label={'Reroll '+options.slots[i]} disabled={!ready||pending} onClick={()=>roll(i)}><Shuffle/></button>}
    </article>)}</div>}
  </>
}

export function Weapons(){
  const [options,setOptions]=useState<Options>(),[catalog,show]=useState<Catalog>()
  const [scope,setScope]=useState('battle-royale'),[showAll,setShowAll]=useState(false),[tab,setTab]=useState('Weapons')
  const [pending,load]=useState(true),[error,fail]=useState(''),[rev,reload]=useState(0)
  const [query,search]=useState(''),[sort,setSort]=useState('Class'),[category,setCategory]=useState(''),[rarity,setRarity]=useState('')
  const [loot,setLoot]=useState(''),[view,setView]=useState('cards'),[previewRarities,setPreviewRarities]=useState<Record<string,string>>({})
  const [selection,select]=useState(''),[selectedVariant,chooseVariant]=useState<Variant>(),[limit,more]=useState(72)
  const [card,setCard]=useState<Card>(),[cardPending,makePending]=useState(false),[code,setCode]=useState(localStorage.shopCode||'')
  const modal=useRef<HTMLDialogElement>(null)
  const grid=useRef<HTMLDivElement>(null),inspector=useRef<HTMLDivElement>(null)
  useEffect(()=>{local<Options>('weapons/options').then(setOptions).catch(report)},[])
  useEffect(()=>{
    let alive=true
    show(undefined);load(true);fail('')
    local<Catalog>('weapons/catalog?scope='+scope+'&all='+(showAll?'1':'0')).then(result=>{if(alive)show(result)})
      .catch(()=>{if(alive)fail(scope==='all'?'Could not load the weapon catalog.':'Could not load this loot pool. Refresh or switch to All weapons.')})
      .finally(()=>{if(alive)load(false)})
    return ()=>{alive=false}
  },[scope,showAll,rev])
  useEffect(()=>{grid.current?.scrollTo(0,0);more(72)},[scope,query,sort,category,rarity,loot,showAll,view])
  useEffect(()=>{if(card&&!modal.current?.open)modal.current?.showModal()},[card])
  const rows=useMemo(()=>{
    const text=query.trim().toLowerCase()
    const list=(catalog?.groups||[]).filter(g=>(!category||category===g.category)&&(!loot||loot===g.loot)&&g.search.includes(text))
      .flatMap(group=>{
        const pinned=rarity&&rarity!=='highest'?rarity:''
        if(pinned&&!group.best[pinned])return []
        const display=rarity==='highest'?group.rarities.at(-1):pinned||group.preferredRarity||group.rarities[0]
        const variant=group.best[previewRarities[group.name]]||(display&&group.best[display])
        return variant?[{group,variant}]:[]
      })
    if(sort==='Class'){
      const order=new Map(catalog?.categories.map(([id],i)=>[id,i]))
      list.sort((a,b)=>(order.get(a.group.category)??99)-(order.get(b.group.category)??99))
    }else if(sort!=='Name'){
      const key=sort==='Damage'?'damagePerShot':sort==='DPS'?'dps':sort==='Magazine'?'clipSize':'reloadTime'
      if(sort==='Reload')list.sort((a,b)=>(a.variant.stats[key]??Infinity)-(b.variant.stats[key]??Infinity))
      else
      list.sort((a,b)=>(b.variant.stats[key]||0)-(a.variant.stats[key]||0))
    }
    return list
  },[catalog,query,sort,category,rarity,loot,previewRarities])
  const selected=rows.find(r=>r.group.name===selection)||rows[0]
  const group=selected?.group
  const variant=selected&&(selectedVariant&&group?.variants.includes(selectedVariant)?selectedVariant:selected.variant)
  const availableCats=new Set(catalog?.groups.map(g=>g.category))
  const availableRarities=new Set(catalog?.groups.flatMap(g=>g.rarities))
  const categories=new Map(catalog?.categories)
  const itemCount=catalog?.groups.filter(g=>g.category==='utility'||g.category==='consumable').length||0
  const hasLootKinds=catalog?.groups.some(g=>g.loot==='regular'||g.loot==='special')
  const sections=new Map<string,{count:number;items:LootRow[]}>()
  rows.forEach((row,index)=>{
    const key=sort==='Class'?row.group.category:'results'
    const section=sections.get(key)||{count:0,items:[]}
    section.count++
    if(index<limit)section.items.push(row)
    sections.set(key,section)
  })
  function chooseRarity(g:Weapon,r:string){
    const v=g.best[r]
    if(!v)return
    setPreviewRarities(old=>({...old,[g.name]:r}))
    select(g.name);chooseVariant(v)
  }
  useEffect(()=>{inspector.current?.scrollTo(0,0)},[group?.name])
  async function share(){
    if(!variant||!group)return
    makePending(true)
    try{setCard(await post<Card>('card',{scope,showAll,name:group.name,id:variant.id,rarity:variant.rarity,code}))}
    catch(e){report(e as Error)}
    finally{makePending(false)}
  }
  return <main className={'work-page weapons-page'+(tab==='Loot Tools'?' loot-page':'')}>
    <header className="weapon-head"><div><h1>Weapons</h1><small role="status">{pending?'Loading loot…':error||(
      (scope==='all'?catalog?.source==='live'?'Live catalog':catalog?.source==='cache'?'Cached catalog':'Bundled catalog':
        catalog?.poolLive?'Current loot pool':'Saved loot pool')+' · '+((catalog?.groups.length||0)-itemCount)+' weapons'+
        (itemCount?' · '+itemCount+' items':''))}</small></div><div>
      <div className="explore-segment" role="group" aria-label="Weapons workspace">{['Weapons','Loot Tools'].map(t=><button key={t} aria-pressed={tab===t} onClick={()=>setTab(t)}>{t==='Weapons'?'Browse':t}</button>)}</div>
      <button title="Refresh stats and loot pool" aria-label="Refresh stats and loot pool" disabled={pending} onClick={()=>reload(n=>n+1)}><RefreshCw/></button>
    </div></header>
    <div className="work-tools weapon-toolbar" role="group" aria-label="Loot pool filters">
      <select aria-label="Loot pool" value={scope} onChange={e=>{setScope(e.target.value);select('');chooseVariant(undefined);setCategory('');setRarity('');setLoot('');setPreviewRarities({})}}>
      {(options?.scopes||[['battle-royale','Battle Royale'],['all','All weapons']]).map(([id,label])=>
        <option key={id} value={id}>{label}</option>)}
      </select>
      {tab!=='Loot Tools'&&<>
        <label className="weapon-search"><Search aria-hidden="true"/><input aria-label="Search weapons and items" type="search" placeholder="Search loot" value={query} onChange={e=>search(e.target.value)}/></label>
        <select aria-label="Category" value={category} onChange={e=>setCategory(e.target.value)}>
          <option value="">All classes</option>
          {catalog?.categories.filter(([id])=>availableCats.has(id)).map(([id,label])=><option key={id} value={id}>{categoryTitles[id]||label}</option>)}
        </select>
        <details className="weapon-filter-menu" onBlur={e=>{if(!e.currentTarget.contains(e.relatedTarget))e.currentTarget.open=false}}
          onKeyDown={e=>{if(e.key==='Escape'){e.currentTarget.open=false;e.currentTarget.querySelector('summary')?.focus()}}}>
          <summary title="Loot and rarity filters"><SlidersHorizontal/> Filters {(loot||rarity)&&<span aria-label="Filters active"/>}</summary>
          <div>
            {hasLootKinds&&<label>Loot <select aria-label="Loot type" value={loot} onChange={e=>setLoot(e.target.value)}>
              <option value="">Everything</option><option value="regular">Regular loot</option><option value="special">Special loot</option>
            </select></label>}
            <label>Rarity <select aria-label="Rarity" value={rarity} onChange={e=>{setRarity(e.target.value);chooseVariant(undefined);setPreviewRarities({})}}>
              <option value="">{scope==='all'?'Default rarity':'Typical rarity'}</option><option value="highest">Highest rarity</option>
              {options?.rarities.filter(r=>availableRarities.has(r)).map(r=><option key={r} value={r}>{title(r)}</option>)}
            </select></label>
            {(loot||rarity)&&<button onClick={()=>{setLoot('');setRarity('');chooseVariant(undefined);setPreviewRarities({})}}>Reset filters</button>}
          </div>
        </details>
        <select aria-label="Sort weapons and items" value={sort} onChange={e=>setSort(e.target.value)}>{['Class','Name','Damage','DPS','Magazine','Reload'].map(s=><option key={s} value={s}>{'Sort: '+s}</option>)}</select>
        <div className="explore-segment weapon-view-switch" role="group" aria-label="Loot view">
          <button title="Cards" aria-label="Cards" aria-pressed={view==='cards'} onClick={()=>setView('cards')}><LayoutGrid/></button>
          <button title="Table" aria-label="Table" aria-pressed={view==='table'} onClick={()=>setView('table')}><List/></button>
        </div>
      </>}
      {scope==='all'&&<label><input type="checkbox" checked={showAll} onChange={e=>setShowAll(e.target.checked)}/>Show hidden items</label>}
    </div>
    {tab==='Loot Tools'?options&&<LootTools key={scope+showAll} options={options} scope={scope} showAll={showAll} ready={!!catalog&&!pending}/>:<>
      <div className="weapon-work">
        <div ref={grid} className="weapon-scroll" role="region" aria-label="Weapon catalog" tabIndex={0}>
          {pending?<div className="skeleton" aria-label="Loading loot"/>:!rows.length?<p className="work-empty">{error||'No items match.'}</p>:<>
            {[...sections].filter(([,section])=>section.items.length).map(([key,section])=><section className="weapon-section" key={key}>
              <h2>{categoryTitles[key]||'Results'} <small>{section.count}</small></h2>
              {view==='cards'?<div className="weapon-tiles">{section.items.map(row=><WeaponTile key={row.group.name} row={row}
                active={row.group===group} open={()=>{select(row.group.name);chooseVariant(row.variant)}} change={r=>chooseRarity(row.group,r)}/>)}</div>:
                <div className="weapon-table-scroll"><table className="weapon-table">
                  <thead><tr><th>Item</th><th>Rarity</th>{atGlance.map(([field,label])=><th key={field}>{label}</th>)}</tr></thead>
                  <tbody>{section.items.map(({group:g,variant:v})=><tr key={g.name} className={g===group?'selected':''}>
                    <td><button aria-pressed={g===group} onClick={()=>{select(g.name);chooseVariant(v)}}>{g.name}</button></td>
                    <td style={{color:tone(v.rarity)[1]}}>{title(v.rarity)}</td>
                    {atGlance.map(([field])=><td key={field}>{statText(field,v.stats[field],true)}</td>)}
                  </tr>)}</tbody>
                </table></div>}
            </section>)}
            {rows.length>limit&&<button className="weapon-more" onClick={()=>more(limit+72)}>Show more</button>}
          </>}
        </div>
        <section className="weapon-inspector" ref={inspector} aria-label="Weapon details">{variant&&group?<>
          <Art key={variant.id+variant.rarity+group.name} variant={variant} large/>
          <h2>{group.name}</h2><small>{[categoryTitles[group.category]||categories.get(group.category),variant.ammoType,group.loot==='special'?'Special loot':''].filter(Boolean).join(' · ')}</small>
          {variant.description&&<p>{variant.description}</p>}
          <Rarity group={group} variant={variant} onChange={r=>chooseRarity(group,r)}/>
          <WeaponStats group={group} variant={variant} groups={catalog?.groups||[]}/>
          {!!variant.sources?.length&&<section className="weapon-detail-sources"><h3>Loot sources</h3><Sources sources={variant.sources}/></section>}
          <div className="work-tools">
            {variant.id&&<button onClick={()=>copy(variant.id)}><Copy/> Copy ID</button>}
            <button disabled={cardPending} onClick={share}><Share2/> {cardPending?'Building…':'Share Card'}</button>
          </div>
          {variant.id&&<details key={group.name}><summary>Item ID</summary><code>{variant.id}</code>
            {group.variants.filter(v=>v.rarity===variant.rarity&&v!==variant).slice(0,40).map((v,i)=><button key={v.id+i} onClick={()=>chooseVariant(v)}>{v.id}</button>)}
          </details>}
        </>:<p className="work-empty">No item selected</p>}</section>
      </div>
    </>}
    <dialog ref={modal} className="weapon-share" onClose={()=>setCard(undefined)}>{card&&<section>
      <header><h2>Weapon card</h2><button aria-label="Close" onClick={()=>modal.current?.close()}><X/></button></header>
      <div className="weapon-share-grid"><img src={imageUrl(card.token)} alt="Generated weapon card"/><div>
        <label>Creator code <input maxLength={32} value={code} onChange={e=>{setCode(e.target.value);localStorage.shopCode=e.target.value}}/></label>
        <button disabled={cardPending} onClick={share}>Update card</button>
        <textarea aria-label="Post text" value={card.text} onChange={e=>setCard({...card,text:e.target.value})}/>
        <div className="work-tools">
          <button onClick={()=>copy(card.text)}>Copy post</button>
          <button onClick={()=>copyImage(imageUrl(card.token)).then(()=>toast('Image copied')).catch(report)}>Copy image</button>
          <button onClick={()=>request('open',{token:card.token}).catch(report)}>Open image</button>
        </div>
      </div></div>
    </section>}</dialog>
  </main>
}
