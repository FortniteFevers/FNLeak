import {useEffect,useRef,useState} from 'react'
import {Search,CornerDownLeft,CheckCircle,AlertCircle} from 'lucide-react'

export function toast(message:string,error=false){
  window.dispatchEvent(new CustomEvent('feedback',{detail:{message,error}}))
}
export function Feedback(){
  const [info,set]=useState<{message:string;error:boolean}>()
  useEffect(()=>{
    let timeout:number
    const show=(e:Event)=>{
      set((e as CustomEvent).detail)
      clearTimeout(timeout)
      timeout=window.setTimeout(()=>set(undefined),3000)
    }
    window.addEventListener('feedback',show)
    return ()=>{clearTimeout(timeout);window.removeEventListener('feedback',show)}
  },[])
  return <div role="status" className="feedback">{info&&<div key={info.message}>
    {info.error?<AlertCircle className="bad"/>:<CheckCircle className="good"/>}{info.message}</div>}</div>
}

export function Palette({actions,close}:{actions:Record<string,()=>void>;close:()=>void}){
  const ref=useRef<HTMLDialogElement>(null)
  const [query,set]=useState('')
  const [index,select]=useState(0)
  const options=Object.keys(actions).filter(k=>k.toLowerCase().includes(query.trim().toLowerCase()))
  useEffect(()=>{ref.current?.showModal()},[])
  useEffect(()=>{ref.current?.querySelector('.highlight')?.scrollIntoView({block:'nearest'})},[index])
  function run(key:string){
    if(!actions[key])return
    ref.current?.close()
    actions[key]()
  }
  return <dialog ref={ref} className="palette" onClose={close} onClick={e=>{if(e.target===ref.current)ref.current.close()}}>
    <section>
      <div><Search/><input autoFocus aria-label="Find command" placeholder="Search commands…" value={query}
        onChange={e=>{set(e.target.value);select(0)}} onKeyDown={e=>{
          if(!options.length)return
          if(e.key==='Enter')run(options[index])
          if(['ArrowUp','ArrowDown'].includes(e.key)){
            e.preventDefault()
            select((index+(e.key==='ArrowDown'?1:-1)+options.length)%options.length)
          }
        }}/><kbd>Esc</kbd></div>
      {options.map((key,i)=><button key={key} className={index===i?'highlight':''} onClick={()=>run(key)}>{key}{index===i&&<CornerDownLeft/>}</button>)}
      {!options.length&&<p>No matching commands</p>}
    </section>
  </dialog>
}

export function Appearance(){
  return <>{Object.entries({theme:['Classic','Midnight','Graphite','Black'],density:['Comfortable','Compact'],motion:['System','Reduced']}).map(([key,options])=>
    <label key={key}>{key[0].toUpperCase()+key.slice(1)}
      <select defaultValue={localStorage[key]||options[0]} onChange={e=>{
        document.documentElement.dataset[key]=localStorage[key]=e.target.value
      }}>{options.map(o=><option key={o}>{o}</option>)}</select>
    </label>)}</>
}
for(const key of ['theme','density','motion']){
  if(localStorage[key])document.documentElement.dataset[key]=localStorage[key]
}
