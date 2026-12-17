import {useEffect,useMemo,useRef,useState} from 'react'
import {ChevronLeft,ChevronRight,Download,Layers,LocateFixed,MapPin,Maximize,Minimize,Minus,Plus,RefreshCw,Search} from 'lucide-react'
import {canvasBlob,decode,local} from '../components/media'
import {toast} from '../components/Workspace'
import {placeMapLabels,type Point} from './mapLabels'

type Season={chapter:string;season:string;version:string;patches:string[]}
type MapInfo={image:string;title:string;version:string;points:Point[];modes:string[]}
type Position={zoom:number;x:number;y:number}
const fit={zoom:1,x:0,y:0}
const message=(e:Error)=>toast(e.message,true)
const patchLabel=(v:string)=>'v'+v.replaceAll('-',' ')
const emptyPoints:Point[]=[]

export function MapViewer({active}:{active:boolean}){
  const [tab,setTab]=useState('current'),[seasons,setSeasons]=useState<Season[]>([])
  const [version,choose]=useState(''),[mode,setMode]=useState('Battle Royale'),[modes,setModes]=useState(['Battle Royale'])
  const [refresh,reload]=useState(0),[pending,loading]=useState(false),[error,fail]=useState('')
  const [map,setMap]=useState<{info:MapInfo;image:HTMLImageElement;key:string}>()
  const [names,setNames]=useState(true),[markers,setMarkers]=useState(false)
  const [named,setNamed]=useState(true),[landmarks,setLandmarks]=useState(false),[locations,showLocations]=useState(true)
  const [versions,showVersions]=useState(true),[patchQuery,searchPatches]=useState(''),[fontReady,setFontReady]=useState(false)
  const [query,search]=useState(''),[selected,select]=useState<Point>()
  const [box,setBox]=useState({width:0,height:0}),[pos,move]=useState<Position>(fit),[full,fullscreen]=useState(false)
  const [exporting,showExport]=useState(false),[area,setArea]=useState('entire'),[resolution,setResolution]=useState('original')
  const [exportLayers,setExportLayers]=useState({names:true,markers:false,only:false,watermark:false})
  const watermark=localStorage.watermark?.trim()||''
  const [saving,saveState]=useState(false)
  const viewport=useRef<HTMLDivElement>(null),dialog=useRef<HTMLDialogElement>(null)
  const drag=useRef<{x:number;y:number;pos:Position}|null>(null)
  const forced=useRef(false)
  const current=tab==='current'
  const key=current?mode:version
  const season=seasons.find(entry=>entry.patches.includes(version))
  const patches=useMemo(()=>seasons.flatMap(s=>s.patches),[seasons])
  const results=patchQuery.trim()?seasons.map(s=>({...s,patches:s.patches.filter(v=>
    (s.chapter+' '+s.season+' '+patchLabel(v)).toLowerCase().includes(patchQuery.trim().toLowerCase()))})).filter(s=>s.patches.length):season?[season]:[]
  const measuring=useRef<CanvasRenderingContext2D|null>(null)
  useEffect(()=>{
    measuring.current=document.createElement('canvas').getContext('2d')
    document.fonts.load('15px MapLabels').catch(()=>{}).then(()=>setFontReady(true))
  },[])
  useEffect(()=>{
    if(!active)return
    let alive=true
    const update=()=>local<Season[]>('maps/archive').then(items=>{
      if(alive){setSeasons(items);choose(v=>v||items.at(-1)?.version||'')}
    }).catch(()=>{})
    update()
    const timer=window.setInterval(()=>{update();reload(n=>n+1)},900000)
    return ()=>{alive=false;clearInterval(timer)}
  },[active])
  useEffect(()=>{
    if(!active||(!current&&!version))return
    let alive=true
    loading(true);fail('')
    const params=new URLSearchParams(current?{mode}:{version})
    if(forced.current){params.set('refresh','1');forced.current=false}
    local<MapInfo>('maps/view?'+params).then(async info=>{
      const image=await decode(info.image)
      if(alive){
        setMap({info,image,key})
        if(current&&info.modes.length)setModes(info.modes)
      }
    }).catch(()=>{if(alive)fail('Map unavailable. Refresh to try again.')}).finally(()=>{if(alive)loading(false)})
    return ()=>{alive=false}
  },[active,tab,key,refresh])
  useEffect(()=>{move(fit);select(undefined);search('')},[key,tab])
  useEffect(()=>{
    const node=viewport.current!
    const watcher=new ResizeObserver(([entry])=>setBox({width:entry.contentRect.width,height:entry.contentRect.height}))
    watcher.observe(node)
    return ()=>watcher.disconnect()
  },[])
  useEffect(()=>{
    if(!full)return
    const keydown=(event:KeyboardEvent)=>{if(event.key==='Escape'&&!dialog.current?.open)fullscreen(false)}
    window.addEventListener('keydown',keydown)
    return ()=>window.removeEventListener('keydown',keydown)
  },[full])
  useEffect(()=>{if(exporting)dialog.current?.showModal()},[exporting])
  const displayed=map?.key===key?map:undefined
  const rawPoints=displayed?.info.points||emptyPoints
  const points=useMemo(()=>rawPoints.filter(p=>p[3]?landmarks:named),[rawPoints,landmarks,named])
  const shown=points.filter(p=>p[0].toLowerCase().includes(query.trim().toLowerCase()))
  const scale=displayed?Math.min(box.width/displayed.image.width,box.height/displayed.image.height):0
  const baseW=(displayed?.image.width||0)*scale,baseH=(displayed?.image.height||0)*scale
  function constrain(p:Position){
    const maxX=Math.max(0,(baseW*p.zoom-box.width)/2),maxY=Math.max(0,(baseH*p.zoom-box.height)/2)
    return {...p,x:Math.max(-maxX,Math.min(maxX,p.x)),y:Math.max(-maxY,Math.min(maxY,p.y))}
  }
  const visible=constrain(pos),w=baseW*pos.zoom,h=baseH*pos.zoom
  const left=(box.width-w)/2+visible.x,top=(box.height-h)/2+visible.y
  const labels=useMemo(()=>{
    const ctx=measuring.current
    if(!fontReady||!names||!w||!h||!ctx)return []
    const size=Math.max(10,Math.min(17,Math.round(baseW/36)))
    return placeMapLabels(points,selected,markers,size,
      {left:Math.max(left,0),top:Math.max(top,0),right:Math.min(left+w,box.width),bottom:Math.min(top+h,box.height)},
      p=>({x:left+p[1]*w,y:top+p[2]*h}),(text,px)=>{
        ctx.font=px+'px MapLabels, sans-serif'
        return ctx.measureText(text).width
      })
  },[fontReady,names,points,selected,markers,w,h,baseW,left,top,box])
  const labeled=new Set(labels.map(l=>l.point))
  function zoom(factor:number,x=0,y=0){
    move(old=>{
      const before=constrain(old)
      const level=Math.min(8,Math.max(1,old.zoom*factor))
      const ratio=level/old.zoom
      return constrain({zoom:level,x:x-(x-before.x)*ratio,y:y-(y-before.y)*ratio})
    })
  }
  useEffect(()=>{
    const node=viewport.current!
    function wheel(event:WheelEvent){
      if(!displayed)return
      event.preventDefault()
      const bounds=node.getBoundingClientRect()
      zoom(Math.exp(Math.max(-150,Math.min(150,-event.deltaY))*.003),event.clientX-bounds.left-box.width/2,event.clientY-bounds.top-box.height/2)
    }
    node.addEventListener('wheel',wheel,{passive:false})
    return ()=>node.removeEventListener('wheel',wheel)
  },[displayed,baseW,baseH,box])
  function center(point:Point){
    select(point)
    const level=Math.max(pos.zoom,2.5)
    move(constrain({zoom:level,x:(.5-point[1])*baseW*level,y:(.5-point[2])*baseH*level}))
  }
  function openExport(){
    setArea('entire');setResolution('original')
    setExportLayers({names:!!displayed?.info.points.length&&names,markers:!!displayed?.info.points.length&&markers,only:false,watermark:false})
    showExport(true)
  }
  async function exportMap(){
    if(!displayed||!w||!h)return
    saveState(true)
    try{
      const img=displayed.image
      const x=area==='entire'?0:Math.max(0,-left)/w*img.width
      const y=area==='entire'?0:Math.max(0,-top)/h*img.height
      const sw=area==='entire'?img.width:Math.min(w,box.width)/w*img.width
      const sh=area==='entire'?img.height:Math.min(h,box.height)/h*img.height
      const ratio=Math.min(resolution==='original'?1:Number(resolution)/Math.max(sw,sh), Math.sqrt(24_000_000/(sw*sh)))
      const canvas=document.createElement('canvas')
      canvas.width=Math.max(1,Math.round(sw*ratio));canvas.height=Math.max(1,Math.round(sh*ratio))
      const ctx=canvas.getContext('2d')!
      ctx.drawImage(img,x,y,sw,sh,0,0,canvas.width,canvas.height)
      const outPoints=exportLayers.only&&selected?[selected]:points
      if(exportLayers.names||exportLayers.watermark)await document.fonts.load('18px MapLabels').catch(()=>{})
      const size=Math.max(10,Math.round(canvas.width/88))
      for(const p of outPoints){
        const px=(p[1]*img.width-x)*ratio,py=(p[2]*img.height-y)*ratio
        if(px<0||py<0||px>canvas.width||py>canvas.height)continue
        ctx.fillStyle=p===selected?'#7eeaff':'white'
        ctx.strokeStyle='#101217';ctx.lineWidth=Math.max(2,size/6)
        if(exportLayers.markers){ctx.beginPath();ctx.arc(px,py,size*.24,0,Math.PI*2);ctx.stroke();ctx.fill()}
      }
      if(exportLayers.names){
        const laidOut=placeMapLabels(outPoints,selected,exportLayers.markers,size,
          {left:0,top:0,right:canvas.width,bottom:canvas.height},
          p=>({x:(p[1]*img.width-x)*ratio,y:(p[2]*img.height-y)*ratio}),(text,px)=>{
            ctx.font=px+'px MapLabels, sans-serif'
            return ctx.measureText(text).width
          })
        ctx.textBaseline='middle';ctx.textAlign='center';ctx.lineJoin='round'
        for(const label of laidOut){
          ctx.font=label.size+'px MapLabels, sans-serif'
          ctx.fillStyle=label.point===selected?'#7eeaff':'white'
          ctx.strokeText(label.text,label.x,label.y);ctx.fillText(label.text,label.x,label.y)
        }
      }
      if(exportLayers.watermark&&watermark){
        ctx.font=size+'px MapLabels, sans-serif'
        ctx.textAlign='left';ctx.textBaseline='top';ctx.lineWidth=2;ctx.strokeStyle='#111';ctx.fillStyle='#fff'
        ctx.strokeText(watermark,12,12,canvas.width-24);ctx.fillText(watermark,12,12,canvas.width-24)
      }
      const result=await local<{name:string;token:string}>('maps/save',await canvasBlob(canvas))
      dialog.current?.close()
      toast('Saved to merged/maps: '+result.name)
    }catch(e){message(e as Error)}
    finally{saveState(false)}
  }
  const index=patches.indexOf(version)
  return <main className={'work-page map-page'+(full?' map-full':'')}>
    <header className="map-head"><div className="map-heading"><h1>Map Viewer</h1><div className="explore-segment" role="group" aria-label="Map source">
      {['current','archive'].map(m=><button key={m} aria-pressed={tab===m} onClick={()=>setTab(m)}>{m==='current'?'Current':'Archive'}</button>)}
    </div>
      <b className="map-version">{(displayed?.info.version||(!current&&version))?patchLabel(displayed?.info.version||version):''}</b>
    </div><div>
      <button aria-label="Refresh map" title="Refresh map" onClick={()=>{forced.current=true;reload(n=>n+1)}}><RefreshCw/> Refresh</button>
      <button className="primary" disabled={!displayed} onClick={openExport}><Download/> Export PNG</button>
    </div></header>
    <div className="work-tools map-toolbar">
      {current?<><select aria-label="Map mode" value={mode} onChange={e=>setMode(e.target.value)}>{modes.map(m=><option key={m}>{m}</option>)}</select>
        <label><input type="checkbox" checked={names} disabled={!displayed?.info.points.length} onChange={e=>setNames(e.target.checked)}/>Names</label>
        <label><input type="checkbox" checked={markers} disabled={!displayed?.info.points.length} onChange={e=>setMarkers(e.target.checked)}/>Markers</label>
        <button className="map-panel-toggle" aria-expanded={locations} disabled={!!displayed&&!rawPoints.length} onClick={()=>showLocations(!locations)}><MapPin/> Locations</button>
      </>:<>
        <select aria-label="Chapter" value={season?.chapter||''} onChange={e=>choose(seasons.find(s=>s.chapter===e.target.value)!.version)}>
          {[...new Set(seasons.map(s=>s.chapter))].map(c=><option key={c}>{c}</option>)}</select>
        <select aria-label="Season" value={season?.version||''} onChange={e=>choose(e.target.value)}>
          {seasons.filter(s=>s.chapter===season?.chapter).map(s=><option key={s.version} value={s.version}>{s.season}</option>)}</select>
        <button title="Previous version" aria-label="Previous version" disabled={index<=0} onClick={()=>choose(patches[index-1])}><ChevronLeft/></button>
        <button title="Next version" aria-label="Next version" disabled={index<0||index+1>=patches.length} onClick={()=>choose(patches[index+1])}><ChevronRight/></button>
        <button className="map-panel-toggle" aria-expanded={versions} onClick={()=>showVersions(!versions)}><Layers/> Versions</button>
      </>}
    </div>
    <div className="map-work">
      <div className="map-viewport" ref={viewport} aria-label="Map canvas" tabIndex={0}
        onKeyDown={e=>{if(e.key==='+'||e.key==='='){e.preventDefault();zoom(1.25)}if(e.key==='-'){e.preventDefault();zoom(.8)}}}
        onPointerDown={e=>{if(!displayed||e.button!==0||(e.target as HTMLElement).closest('button'))return;drag.current={x:e.clientX,y:e.clientY,pos:visible};e.currentTarget.setPointerCapture(e.pointerId)}}
        onPointerMove={e=>{const start=drag.current;if(start)move(constrain({...start.pos,x:start.pos.x+e.clientX-start.x,y:start.pos.y+e.clientY-start.y}))}}
        onLostPointerCapture={()=>{drag.current=null}}
        onDoubleClick={e=>{if(!(e.target as HTMLElement).closest('button'))zoom(1.5)}}>
        {displayed&&<div className="map-plane" style={{width:w,height:h,left,top}}>
          <img src={displayed.info.image} alt={displayed.info.title} draggable={false}/>
        </div>}
        {markers&&points.map((p,i)=>{
          const x=left+p[1]*w,y=top+p[2]*h
          return x>=0&&x<=box.width&&y>=0&&y<=box.height?<button key={i} title={p[0]} aria-label={p[0]} tabIndex={labeled.has(p)?-1:0} className={'map-point map-marker'+(p===selected?' selected':'')} style={{left:x,top:y}} onClick={()=>center(p)}><i/></button>:null
        })}
        {labels.map(({point,text,x,y,size},i)=><button key={i} title={point[0]} className={'map-point map-label'+(point===selected?' selected':'')} style={{left:x,top:y,fontSize:size}} onClick={()=>center(point)}>{text}</button>)}
        {!displayed&&<p className="map-message" role="status">{error||(pending?'Loading map…':'No map selected')}</p>}
      </div>
      {current&&locations&&!!rawPoints.length&&<section className="map-locations" aria-label="Locations">
        <h2>Locations <small>{shown.length}</small></h2>
        <label className="map-check"><input type="checkbox" checked={named} onChange={e=>setNamed(e.target.checked)}/>Named locations</label>
        <label className="map-check"><input type="checkbox" checked={landmarks} onChange={e=>setLandmarks(e.target.checked)}/>Landmarks</label>
        <label className="map-search"><Search aria-hidden="true"/><input type="search" aria-label="Find a location" placeholder="Find a location" value={query} onChange={e=>search(e.target.value)}/></label>
        <div className="map-location-list">{[false,true].map(landmark=>{
          const items=shown.filter(p=>p[3]===landmark)
          return items.length?<div key={String(landmark)}><h3>{landmark?'Landmarks':'Named locations'}</h3>
            {items.map((p,i)=><button key={i} aria-pressed={p===selected} onClick={()=>center(p)}>{p[0]}</button>)}</div>:null
        })}
          {!shown.length&&<small>No matching locations.</small>}
        </div>
      </section>}
      {!current&&versions&&<section className="map-locations map-versions" aria-label="Map versions">
        <h2>Versions <small>{patches.length}</small></h2>
        <label className="map-search"><Search aria-hidden="true"/><input type="search" aria-label="Search versions" placeholder="Search all versions" value={patchQuery} onChange={e=>searchPatches(e.target.value)}/></label>
        <div className="map-location-list">{results.map(s=><div key={s.version}>
          <h3>{s.chapter} · {s.season}</h3>{s.patches.map(v=><button key={v} aria-pressed={v===version} onClick={()=>choose(v)}>{patchLabel(v)}</button>)}
        </div>)}
        {!results.length&&<small>{seasons.length?'No matching versions.':'Loading versions…'}</small>}</div>
      </section>}
    </div>
    <div className="work-tools map-foot">
      <button aria-label="Zoom out" title="Zoom out" disabled={!displayed||pos.zoom===1} onClick={()=>zoom(.8)}><Minus/></button>
      <button aria-label="Zoom in" title="Zoom in" disabled={!displayed||pos.zoom===8} onClick={()=>zoom(1.25)}><Plus/></button>
      <button aria-label="Fit map" title="Fit map" disabled={!displayed} onClick={()=>move(fit)}><LocateFixed/> Fit</button>
      <span>{Math.round(pos.zoom*100)}%</span>
      {displayed&&<small role="status">{error?'Update failed. Showing previous map.':pending?'Updating…':current&&!displayed.info.points.length?'Image only':''}</small>}
      <button className="map-expand" aria-label={full?'Exit full screen':'Full screen'} title={full?'Exit full screen':'Full screen'} onClick={()=>fullscreen(!full)}>{full?<Minimize/>:<Maximize/>} {full?'Exit full screen':'Full screen'}</button>
    </div>
    <dialog className="classic-dialog map-export-dialog" aria-label="Export map" ref={dialog} onClose={()=>showExport(false)}><section>
      <header><h2>{displayed?.info.title||'Export map'}</h2></header>
      <div className="classic-segment" aria-label="Map export area">{[['entire','Entire map'],['view','Current view']].map(([key,title])=>
        <button key={key} aria-pressed={area===key} onClick={()=>setArea(key)}>{title}</button>)}</div>
      <select aria-label="Export resolution" value={resolution} onChange={e=>setResolution(e.target.value)}><option value="original">Original</option><option value="2048">2048 px</option><option value="1024">1024 px</option></select>
      <div className="map-export-options">
        {([['names','Location names',!!displayed?.info.points.length],['markers','Markers',!!displayed?.info.points.length],['only','Selected location only',!!selected],['watermark','Watermark',!!watermark]] as const).map(([key,title,enabled])=>
          <label key={key}><input type="checkbox" disabled={!enabled} checked={exportLayers[key]} onChange={e=>setExportLayers(o=>({...o,[key]:e.target.checked}))}/>{title}</label>)}
      </div>
      <div className="classic-dialog-actions"><button onClick={()=>dialog.current?.close()}>Cancel</button><button disabled={saving||!displayed} className="primary" onClick={exportMap}>{saving?'Saving…':'Export PNG'}</button></div>
    </section></dialog>
  </main>
}
