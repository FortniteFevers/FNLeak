import {useEffect,useMemo,useRef,useState} from 'react'
import {Copy,Music2,Play,RefreshCw,Search} from 'lucide-react'
import {copyImage,local} from '../components/media'
import {toast} from '../components/Workspace'

type Track={title:string;artist:string;albumArt:string;price:number;spotify:string;appleMusic:string;
  releaseYear?:number;bpm?:number;duration?:number;difficulty?:Record<string,number>;
  album?:string;genres?:string[];added?:string;outDate?:string}
const parts=[['guitar','Lead'],['bass','Bass'],['drums','Drums'],['vocals','Vocals'],['plasticGuitar','Pro Lead'],['plasticBass','Pro Bass'],['plasticDrums','Pro Drums']]
const duration=(seconds?:number)=>seconds?Math.floor(seconds/60)+':'+String(seconds%60).padStart(2,'0'):''
function AlbumArt({track}:{track:Track}){
  const [failed,setFailed]=useState(false)
  return track.albumArt&&!failed?<img src={track.albumArt} alt="" loading="lazy" onError={()=>setFailed(true)}/>:<span className="jam-no-art"><Music2 aria-label="No cover art"/></span>
}

function TrackCover({track}:{track:Track}){
  const [picture,show]=useState('')
  useEffect(()=>{
    let active=true
    if(!track.albumArt){show('');return}
    const cover=new Image()
    cover.src=track.albumArt
    cover.decode().then(()=>{if(active)show(track.albumArt)}).catch(()=>{if(active)show('')})
    return ()=>{active=false}
  },[track.albumArt])
  return <div className="jam-cover">{picture?<div className="jam-cover-scene" key={picture}>
      <img className="jam-cover-backdrop" src={picture} alt=""/>
      <img className="jam-cover-art" src={picture} alt=""/>
    </div>:<span className="jam-no-art"><Music2/></span>}</div>
}

export function JamTracks(){
  const [tracks,load]=useState<Track[]>([]),[revision,refresh]=useState(0)
  const [state,status]=useState('loading'),[query,setQuery]=useState(''),[sort,setSort]=useState('Featured')
  const [view,setView]=useState(localStorage.jamView==='Songs'?'Songs':'Albums')
  const [selected,select]=useState<Track>()
  const library=useRef<HTMLDivElement>(null)
  useEffect(()=>{
    let alive=true
    status('loading')
    local<Track[]>('shop/tracks').then(data=>{
      if(alive){load(data);select(old=>data.find(t=>t.title===old?.title&&t.artist===old.artist)||data[0]);status('ready')}
    }).catch(()=>{if(alive)status('error')})
    return ()=>{alive=false}
  },[revision])
  const shown=useMemo(()=>{
    const q=query.trim().toLowerCase()
    const result=tracks.filter(t=>[t.title,t.artist,t.album].some(s=>s?.toLowerCase().includes(q)))
    if(sort==='Newest')result.sort((a,b)=>(b.added||'').localeCompare(a.added||''))
    if(sort==='Title')result.sort((a,b)=>a.title.localeCompare(b.title))
    if(sort==='Artist')result.sort((a,b)=>a.artist.localeCompare(b.artist)||a.title.localeCompare(b.title))
    return result
  },[tracks,query,sort])
  useEffect(()=>library.current?.scrollTo(0,0),[query,sort,view])
  function copied(task:Promise<unknown>,what:string){
    task.then(()=>toast(what+' copied')).catch(()=>toast('Could not copy '+what.toLowerCase(),true))
  }
  const minutes=Math.floor(tracks.reduce((sum,t)=>sum+(t.duration||0),0)/60)
  const statusText=state==='ready'
    ?(query?`${shown.length} of `:'')+`${tracks.length} tracks in today's shop`+(minutes?` · ${Math.floor(minutes/60)} hr ${minutes%60} min`:'')
    :state==='error'?'Could not load Jam Tracks.':'Loading Jam Tracks…'
  return <main className="work-page library-page">
    <header className="jam-head"><div><h1>Jam Tracks</h1><p role="status">{statusText}</p></div><div>
      <div className="explore-segment" role="group" aria-label="Library view">{['Albums','Songs'].map(mode=><button key={mode} aria-pressed={mode===view} onClick={()=>{setView(mode);localStorage.jamView=mode}}>{mode}</button>)}</div>
      <button title="Refresh Jam Tracks" aria-label="Refresh Jam Tracks" disabled={state==='loading'} onClick={()=>refresh(n=>n+1)}><RefreshCw/> Refresh</button>
    </div></header>
    <div className="work-tools jam-toolbar">
      <label className="jam-search"><Search aria-hidden="true"/><input type="search" aria-label="Search Jam Tracks" placeholder="Search title, artist, or album" value={query} onChange={e=>setQuery(e.target.value)}/></label>
      <div className="explore-segment jam-sort" role="group" aria-label="Sort Jam Tracks">{['Featured','Newest','Title','Artist'].map(s=><button key={s} aria-pressed={sort===s} onClick={()=>setSort(s)}>{s}</button>)}</div>
    </div>
    <div className="jam-layout">
      <div ref={library} className="jam-library" role="region" aria-label="Track library" tabIndex={0}>
        {state==='loading'&&!tracks.length?<div className="skeleton"/>:state==='ready'&&!shown.length?<p className="work-empty">{tracks.length?'No matching tracks.':'No Jam Tracks in the shop right now.'}</p>:null}
        <div className={view==='Albums'?'jam-albums':'jam-songs'}>{shown.map((t,i)=><button key={t.title+'-'+t.artist+'-'+i} aria-pressed={selected===t} onClick={()=>select(t)}>
          <AlbumArt key={t.albumArt} track={t}/><span><strong>{t.title||'Unknown track'}</strong><small>{t.artist}</small></span>
          {view==='Songs'&&<small>{duration(t.duration)}</small>}
        </button>)}</div>
      </div>
      <section className="jam-inspector" aria-label="Track details">
        {selected?<><TrackCover track={selected}/><div className="jam-track-content" key={selected.title+"-"+selected.artist}><h2>{selected.title}</h2><p>{selected.artist}</p>
          <small>{[selected.releaseYear,duration(selected.duration),selected.bpm&&selected.bpm+' BPM',selected.genres?.join(', ')].filter(Boolean).join(' · ')}</small>
          {selected.album&&<p>{selected.album}</p>}
          <div className="jam-actions">
            <a className="jam-spotify" href={selected.spotify} target="_blank" rel="noreferrer"><Play fill="currentColor"/> Spotify</a>
            <a className="jam-apple" href={selected.appleMusic} target="_blank" rel="noreferrer">Apple Music</a>
            <button onClick={()=>copied(navigator.clipboard.writeText([selected.title+' by '+selected.artist,selected.price.toLocaleString()+' V-Bucks','#FortniteFestival #FNLeak'].join('\n')),'Post text')}><Copy/> Copy post</button>
            <button disabled={!selected.albumArt} onClick={()=>copied(copyImage(selected.albumArt),'Cover')}><Copy/> Copy cover</button>
          </div>
          {parts.some(([key])=>(selected.difficulty?.[key]??99)<=6)&&<><h3>Difficulty</h3><div className="jam-parts">
            {parts.map(([key,name])=>{const level=selected.difficulty?.[key];return level!==undefined&&level>=0&&level<=6?<label key={key}>{name}<progress max={7} value={level+1}/></label>:null})}
          </div></>}
          <div className="jam-price"><b>{selected.price.toLocaleString()} V-Bucks</b>{selected.outDate&&<small>In the shop until {new Date(selected.outDate).toLocaleDateString(undefined,{month:'long',day:'numeric',timeZone:'UTC'})}</small>}</div>
        </div></>:<p className="work-empty">No track selected</p>}
      </section>
    </div>
  </main>
}
