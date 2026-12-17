import {useEffect,useState} from 'react'
import {toast} from './components/Workspace'
import {Copy, Star} from 'lucide-react'
import {Cosmetic,Detail,Listing,imageUrl,request,settings} from './cosmeticData'

export function Preview({item,offer,enlarge,refresh,watched,toggle}:{watched:boolean;toggle:()=>void;item:Cosmetic;offer?:Listing;enlarge:(url:string)=>void;refresh:number}){
  const [detail,show]=useState<Detail>()
  const [featured,setFeatured]=useState(localStorage.featured==='on')
  const [error,setError]=useState(false)
  const [retry,reload]=useState(0)
  const notify=(message:string)=>toast(message,message.startsWith('Could'))
  const [posting,setPosting]=useState(false)

  useEffect(()=>{
    let active=true
    show(undefined)
    setError(false)

    request<Detail>('preview',{id:item.id,featured,...settings()}).then(d=>{if(active)show(d)})
      .catch(()=>{if(active)setError(true)})
    return ()=>{active=false}
  },[item,featured,retry,refresh])
  const url=detail?imageUrl(detail.token):''
  async function action(name:string){
    try{
      if(name==='id'){
        await navigator.clipboard.writeText(item.id)
        notify('Copied ID')
      } else if(name==='open'){
        await request('open',{token:detail?.token})
      } else if(name==='compose'&&detail?.canPost){
        if(!confirm('Post '+item.name+' with this card to X?'))return
        setPosting(true)
        await request('post',{id:item.id,token:detail.token})
        notify('Posted to X.')
      } else {
        const blob=fetch(url).then(r=>r.blob())
        await navigator.clipboard.write([new ClipboardItem({'image/png':blob})])
        notify('Image copied')
        if(name==='compose'){
          await request('compose',{id:item.id})
          notify('Image copied. Paste it into your X draft.')
        }
      }
    }catch{notify('Could not complete that action.')}
    finally{setPosting(false)}
  }
  return <div className="cos-detail" key={item.id}>
    {detail?<button className="cos-preview" title="Enlarge card" onClick={()=>enlarge(url)}><img src={url} alt={item.name}/></button>
      :<div className="cos-wait">{error?<button onClick={()=>reload(n=>n+1)}>Retry preview</button>:<span className="skeleton" aria-label="Making card"/>}</div>}
    <h2>{item.name}</h2>
    <p>{item.type} · {item.tier}</p>
    {item.set&&<p>Set: {item.set}</p>}
    {detail?.intro?.chapter&&<p>Introduced: Chapter {detail.intro.chapter}, Season {detail.intro.season}</p>}
    <p>{detail?.description}</p>
    {offer&&<p className="good">In shop · {offer.price.toLocaleString()} V-Bucks {offer.bundle&&' · in '+offer.bundle} {offer.out&&' · leaves '+offer.out.slice(0,10)}</p>}
    <button className="cos-id" title="Copy ID" onClick={()=>action('id')}><code>{item.id}</code><Copy/></button>
    {!!detail?.styles.length&&<><b>Styles · {detail.styles.length}</b>
      <div className="variants">{detail.styles.map((s,i)=>
        <button key={i} title={s.name} onClick={()=>enlarge(s.image)}><img alt={s.name} src={s.image}/></button>)}</div></>}
    <div className="cos-actions">
      <button disabled={!detail||posting} title={detail?.canPost?'Post card to X':'Copy card and open X draft'} onClick={()=>action('compose')}>Tweet card</button>
      <button disabled={!detail} onClick={()=>action('copy')}>Copy image</button>
      <button disabled={!detail} onClick={()=>action('open')}>Open image</button>
      <button disabled={!detail} aria-pressed={watched} onClick={toggle}><Star size={14} fill={watched?'currentColor':'none'}/> {watched?'Watching':'Watch'}</button>
    </div>
    <label><input type="checkbox" checked={featured} onChange={e=>{
      setFeatured(e.target.checked);localStorage.featured=e.target.checked?'on':'off'
    }}/> Use featured art on the card</label>

  </div>
}
