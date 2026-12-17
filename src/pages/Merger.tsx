import {useEffect,useRef,useState} from 'react'
import {ArrowLeft,ArrowRight,Check,Copy,FolderOpen,Save,Send,Upload,X} from 'lucide-react'
import {canvasBlob,local} from '../components/media'
import {toast} from '../components/Workspace'
import {request} from '../cosmeticData'
import {drawMerge} from './mergerCanvas'

export type MergeCard={name:string;url:string}
function loadImage(src:string){
  return new Promise<HTMLImageElement>((resolve,reject)=>{
    const image=new Image()
    image.onload=()=>resolve(image)
    image.onerror=()=>reject(new Error('Could not read image.'))
    image.src=src
  })
}
function encodeBase64(blob:Blob){
  return new Promise<string>((resolve,reject)=>{
    const reader=new FileReader()
    reader.onload=()=>resolve(String(reader.result).split(',')[1])
    reader.onerror=()=>reject(new Error('Could not encode image.'))
    reader.readAsDataURL(blob)
  })
}
export function Merger({incoming}:{incoming:MergeCard[]}){
  const [items,set]=useState<(MergeCard&{id:number;selected:boolean})[]>([])
  const [cols,columns]=useState(5),[gap,spacing]=useState(8),[scale,resize]=useState(100)
  const [bg,color]=useState('#191b20'),[title,header]=useState(''),[mark,watermark]=useState('')
  const [format,setFormat]=useState('png'),[ready,setReady]=useState(false),[busy,setBusy]=useState(false)
  const [auto,autoOpen]=useState(localStorage.openMerge==='yes')
  const [error,fail]=useState('')
  const [size,setSize]=useState<{width:number;height:number}>()
  const [canPost,setCanPost]=useState(false),[caption,setCaption]=useState(''),[sharing,setSharing]=useState(false)
  const canvas=useRef<HTMLCanvasElement>(null),input=useRef<HTMLInputElement>(null),id=useRef(0)
  const tweetDialog=useRef<HTMLDialogElement>(null)
  const source=useRef(new Map<string,Promise<HTMLImageElement>>())
  const current=useRef<{images:HTMLImageElement[];layout:Parameters<typeof drawMerge>[2]}|undefined>(undefined)
  const objects=useRef<string[]>([]),drag=useRef<number|null>(null)
  function append(cards:MergeCard[]){
    const next=cards.map(c=>({...c,id:++id.current,selected:true}))
    set(old=>[...old,...next].slice(0,160))
  }
  useEffect(()=>{if(incoming.length)append(incoming)},[incoming])
  useEffect(()=>()=>objects.current.forEach(URL.revokeObjectURL),[])
  function importFiles(files:FileList|null){
    const accepted=Array.from(files||[]).filter(f=>f.type.startsWith('image/')&&f.size<=32_000_000)
    if(!accepted.length){toast('No supported images found',true);return}
    append(accepted.slice(0,160-items.length).map(f=>{
      const url=URL.createObjectURL(f);objects.current.push(url)
      return {name:f.name,url}
    }))
  }
  useEffect(()=>{
    let alive=true
    setReady(false);fail('')
    const selected=items.filter(i=>i.selected)
    const urls=new Set(items.map(item=>item.url))
    for(const url of source.current.keys())if(!urls.has(url))source.current.delete(url)
    if(!selected.length){setSize(undefined);return}
    const art=selected.map(i=>{
      const cached=source.current.get(i.url)
      if(cached)return cached
      const image=loadImage(i.url)
      source.current.set(i.url,image)
      return image
    })
    const font=title.trim()?document.fonts.load('24px Burbank').catch(()=>[]):[]
    Promise.all([Promise.allSettled(art),font]).then(([results])=>{
      if(!alive||!canvas.current)return
      const images=results.flatMap(result=>result.status==='fulfilled'?[result.value]:[])
      if(!images.length)throw new Error('Could not read the selected images.')
      const layout={cols,gap,scale,bg,title:title.trim(),mark:mark.trim()}
      setSize(drawMerge(canvas.current,images,layout,1800))
      current.current={images,layout}
      if(images.length!==selected.length)fail(`${selected.length-images.length} unreadable image(s) skipped.`)
      setReady(true)
    }).catch(e=>{if(alive){setSize(undefined);fail(e.message||'Could not render the preview.')}})
    return ()=>{alive=false}
  },[items,cols,gap,scale,bg,title,mark])
  function move(from:number,to:number){
    if(to<0||to>=items.length||from===to)return
    set(old=>{const next=old.slice();next.splice(to,0,...next.splice(from,1));return next})
  }
  async function exportBlob(type='image/png',fit?:number){
    const snapshot=current.current
    if(!ready||!snapshot)throw new Error('Wait for the preview to finish.')
    const output=document.createElement('canvas')
    drawMerge(output,snapshot.images,snapshot.layout,fit)
    try{
      const blob=await canvasBlob(output,type)
      if(blob.type!==type)throw new Error('This webview cannot encode '+type.split('/')[1].toUpperCase()+'.')
      return blob
    }finally{output.width=0;output.height=0}
  }
  function copy(){
    return navigator.clipboard.write([new ClipboardItem({'image/png':exportBlob('image/png',4096)})])
  }
  function showTweet(){
    setCaption(title.trim())
    setCanPost(false)
    tweetDialog.current?.showModal()
    local<{canPost:boolean}>('merger/share').then(data=>setCanPost(data.canPost)).catch(()=>{})
  }
  async function share(direct:boolean){
    setSharing(true)
    try{
      if(direct){
        let blob=await exportBlob('image/jpeg',4096)
        if(blob.size>5_000_000)blob=await exportBlob('image/jpeg',2560)
        await local('merger/post',JSON.stringify({text:caption,image:await encodeBase64(blob)}))
        toast('Posted to X')
      }else{
        await copy()
        await local('merger/compose',JSON.stringify({text:caption}))
        toast('Image copied. Paste it into your X draft.')
      }
      tweetDialog.current?.close()
    }catch(e){toast((e as Error).message||'Could not share image.',true)}
    finally{setSharing(false)}
  }
  async function save(){
    setBusy(true)
    try{
      const type=format==='jpg'?'image/jpeg':'image/'+format
      const blob=await exportBlob(type)
      const file=await local<{token:string;name:string}>('merger/save',blob)
      toast('Saved to merged: '+file.name)
      if(auto)await request('open',{token:file.token})
    }catch(e){toast((e as Error).message,true)}
    finally{setBusy(false)}
  }
  return <main className="work-page merger-page" onDragOver={e=>e.preventDefault()} onDrop={e=>{e.preventDefault();if(e.dataTransfer.files.length)importFiles(e.dataTransfer.files)}}>
    <header><h1>Merger</h1><div>
      <input ref={input} type="file" accept="image/*" multiple hidden onChange={e=>{importFiles(e.target.files);e.target.value=''}}/>
      <button onClick={()=>input.current?.click()}><Upload/> Import images</button>
      <button onClick={()=>local('shop/open','{}').catch(e=>toast(e.message,true))}><FolderOpen/> Open merged</button>
    </div></header>
    <div className="work-tools">
      <label>Columns <input type="number" min="1" max="12" value={cols} onChange={e=>columns(Math.max(1,Math.min(12,+e.target.value)))}/></label>
      <label>Spacing <input type="number" min="0" max="64" value={gap} onChange={e=>spacing(Math.max(0,Math.min(64,+e.target.value)))}/></label>
      <label>Scale <select value={scale} onChange={e=>resize(+e.target.value)}>{[25,50,75,100,150,200].map(n=><option key={n} value={n}>{n}%</option>)}</select></label>
      <label>Background <input type="color" value={bg} onChange={e=>color(e.target.value)}/></label>
      <input aria-label="Header" placeholder="Header" maxLength={100} value={title} onChange={e=>header(e.target.value)}/>
      <input aria-label="Watermark" placeholder="Watermark" maxLength={80} value={mark} onChange={e=>watermark(e.target.value)}/>
    </div>
    <div className="merge-work">
      <section className="merge-inputs"><div className="work-tools"><b>{items.filter(i=>i.selected).length} / {items.length} selected</b>
        <button onClick={()=>set(items.map(i=>({...i,selected:true})))}>All</button>
        <button onClick={()=>set(items.map(i=>({...i,selected:false})))}>None</button>
        <button onClick={()=>set([])}>Clear</button></div>
        <div className="merge-list">{items.map((item,i)=><div key={item.id} draggable onDragStart={e=>{drag.current=i;e.dataTransfer.setData('text/plain',item.name)}} onDragEnd={()=>drag.current=null} onDrop={e=>{if(drag.current!==null&&!e.dataTransfer.files.length){e.stopPropagation();move(drag.current,i);drag.current=null}}}>
          <button aria-pressed={item.selected} title={item.name} onClick={()=>set(items.map(v=>v.id===item.id?{...v,selected:!v.selected}:v))}><img src={item.url} alt={item.name}/>{item.selected&&<Check/>}</button>
          <div><button title="Move earlier" disabled={!i} onClick={()=>move(i,i-1)}><ArrowLeft/></button><button title="Move later" disabled={i===items.length-1} onClick={()=>move(i,i+1)}><ArrowRight/></button></div>
        </div>)}</div>
        {!items.length&&<p className="work-empty">No images imported</p>}
      </section>
      <section className="merge-result" aria-label="Merge output">
        <header><h2>Preview</h2>{size&&<small>{size.width.toLocaleString()} × {size.height.toLocaleString()} px</small>}</header>
        <div className="work-tools merge-actions">
          <button disabled={!ready} onClick={async()=>{try{await copy();toast('Image copied')}catch(e){toast((e as Error).message||'Copy failed',true)}}}><Copy/> Copy Image</button>
          <button disabled={!ready} onClick={showTweet}><Send/> Tweet Image</button>
          <button className="primary" disabled={!ready||busy} onClick={save}><Save/> Save Merge</button>
        </div>
        <div className="merge-preview">
          <canvas ref={canvas} hidden={!size} aria-label="Merged image preview"/>
          {!size&&<p className="work-empty">{error||(items.some(i=>i.selected)?'Rendering preview…':'No preview')}</p>}
        </div>
        {size&&error&&<small role="status">{error}</small>}
        <div className="work-tools merge-export-options">
          <label>Format <select aria-label="Image format" value={format} onChange={e=>setFormat(e.target.value)}><option value="png">PNG</option><option value="jpg">JPEG</option><option value="webp">WebP</option></select></label>
          <label><input type="checkbox" checked={auto} onChange={e=>{autoOpen(e.target.checked);localStorage.openMerge=e.target.checked?'yes':'no'}}/>Open after saving</label>
        </div>
      </section>
    </div>
    <dialog ref={tweetDialog} aria-label="Tweet Image" className="merge-tweet" onCancel={e=>{if(sharing)e.preventDefault()}}>
      <section>
        <header><h2>Tweet Image</h2><button aria-label="Close" disabled={sharing} onClick={()=>tweetDialog.current?.close()}><X/></button></header>
        <textarea aria-label="Caption" placeholder="Caption" maxLength={280} value={caption} onChange={e=>setCaption(e.target.value)}/>
        <div className="work-tools"><button disabled={!ready||sharing} onClick={()=>share(false)}><Copy/> Copy & Open X Draft</button>
          {canPost&&<button className="primary" disabled={!ready||sharing} onClick={()=>share(true)}><Send/> Post to X</button>}</div>
      </section>
    </dialog>
  </main>
}
