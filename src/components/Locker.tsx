import {createPortal} from 'react-dom'
import {useEffect,useRef,useState} from 'react'
import {Check,Copy,Eye,Star,Layers,ShoppingBag} from 'lucide-react'
import type {Cosmetic} from '../cosmeticData'
import {toast} from './Workspace'

const colors:Record<string,string>={legendary:'#ffab52',epic:'#ca95ff',rare:'#70b9ff',uncommon:'#7be193',common:'#c0c7d1'}

type Props={item:Cosmetic;active:boolean;selecting:boolean;watched:boolean;shop:boolean;
  click:()=>void;preview:()=>void;watch:()=>void}

export function Tile({item:c,active,selecting,watched,shop,click,preview,watch}:Props){
  const [menu,set]=useState<{left:number;top:number}>()
  const ref=useRef<HTMLDivElement>(null)
  useEffect(()=>{
    if(!menu)return
    const close=()=>set(undefined)
    function outside(e:Event){if(!ref.current?.contains(e.target as Node))close()}
    function esc(e:KeyboardEvent){if(e.key==='Escape')close()}
    window.addEventListener('pointerdown',outside)
    window.addEventListener('scroll',close,true)
    window.addEventListener('keydown',esc)
    return ()=>{
      window.removeEventListener('pointerdown',outside)
      window.removeEventListener('scroll',close,true)
      window.removeEventListener('keydown',esc)
    }
  },[menu])
  const label=watched?'Unwatch':'Watch'
  async function copy(){
    try{await navigator.clipboard.writeText(c.id);toast('ID copied')}
    catch{toast('Could not copy ID',true)}
  }
  return <div className="tile" onContextMenu={e=>{
    e.preventDefault()
    set({left:Math.min(innerWidth-180,e.clientX),top:Math.min(innerHeight-132,e.clientY)})
  }}>
    <button className="cos-item" title={c.name+' · '+c.tier} aria-pressed={active} onClick={click}>
      <img loading="lazy" src={'/api/cards/thumb/'+encodeURIComponent(c.id)} alt=""/>
      {selecting&&<i>{active&&<Check/>}</i>}
      <b>{c.name}</b><small><span className="tier-dot" title={c.tier} style={{background:colors[c.rarity]||'#79e5dc'}}/>{c.type}</small>
    </button>
    <div className="flags">{shop&&<ShoppingBag aria-label="In shop"/>}{c.variants&&<Layers aria-label="Styles"/>}</div>
    <div className="quick">
      <button title={label} aria-pressed={watched} onClick={watch}><Star fill={watched?'currentColor':'none'}/></button>
      <button title="Copy ID" onClick={copy}><Copy/></button>
    </div>
    {menu&&createPortal(<div ref={ref} className="context" style={menu} onClick={()=>set(undefined)}>
      <button onClick={preview}><Eye/>Preview</button>
      <button onClick={watch}><Star/>{label}</button>
      <button onClick={copy}><Copy/>Copy ID</button>
    </div>,document.body)}
  </div>
}

export function Splitter(){
  function resize(node:HTMLElement,value:number){
    const body=node.parentElement!
    const width=Math.round(Math.max(220,Math.min(560,body.clientWidth*.48,value)))
    body.style.setProperty('--preview',width+'px')
    localStorage.previewWidth=String(width)
  }
  return <button className="splitter" title="Resize preview" aria-label="Resize preview"
    onPointerDown={e=>e.currentTarget.setPointerCapture(e.pointerId)}
    onPointerMove={e=>{
      const node=e.currentTarget
      if(node.hasPointerCapture(e.pointerId))resize(node,node.parentElement!.getBoundingClientRect().right-e.clientX)
    }}
    onDoubleClick={e=>resize(e.currentTarget,330)}
    onKeyDown={e=>{
      if(['ArrowLeft','ArrowRight'].includes(e.key))
        resize(e.currentTarget,e.currentTarget.nextElementSibling!.clientWidth+(e.key==='ArrowLeft'?16:-16))
    }}/>
}
