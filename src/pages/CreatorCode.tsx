import {useState,type FormEvent} from 'react'
import {Search,Copy} from 'lucide-react'
import {local} from '../components/media'
import {toast} from '../components/Workspace'

type Creator={found:boolean;code:string;active?:boolean;verified?:boolean;name?:string}
type Island={found:boolean;code:string;title?:string;creator?:string;date?:string;metrics?:Record<string,number>}
const definitions=[['peakCCU','Peak concurrent players'],['plays','Plays'],['uniquePlayers','Unique players'],['minutesPlayed','Minutes played']]
const format=(n?:number)=>n===undefined?'—':n.toLocaleString()
function useLookup<T>(name:string){
  const [value,setValue]=useState(''),[result,setResult]=useState<T>(),[pending,setPending]=useState(false),[error,setError]=useState('')
  async function submit(e:FormEvent<HTMLFormElement>){
    e.preventDefault()
    const q=value.trim()
    if(!q||pending)return
    setResult(undefined);setError('')
    if(name==='island'&&!/^\d{4}-?\d{4}-?\d{4}$/.test(q.replace(/\s/g,''))){
      setError('Enter a 12-digit island code, such as 1234-5678-9012.')
      return
    }
    setPending(true)
    try{setResult(await local<T>('creator/'+name+'?q='+encodeURIComponent(q)))}
    catch{setError('The lookup service did not respond. Try again in a moment.')}
    finally{setPending(false)}
  }
  return {value,setValue,result,pending,error,submit}
}
export function CreatorCode(){
  const creator=useLookup<Creator>('code'),island=useLookup<Island>('island')
  const found=island.result?.found?island.result:undefined
  const metrics=found?.metrics
  function copy(value:string){
    navigator.clipboard.writeText(value).then(()=>toast('Code copied')).catch(()=>toast('Could not copy code',true))
  }
  return <main className="work-page creator-page">
    <h1>Creator Code</h1>
    <section>
      <h2>Creator lookup</h2>
      <form className="work-tools" onSubmit={creator.submit}>
        <input aria-label="Creator code" placeholder="Creator code" maxLength={64} value={creator.value} onChange={e=>creator.setValue(e.target.value)}/>
        <button className="primary" disabled={creator.pending||!creator.value.trim()}><Search/> Look Up</button>
      </form>
      {creator.error&&<p role="alert" className="bad">{creator.error}</p>}
      {creator.pending&&<p role="status">Looking up creator…</p>}
      {creator.result&&(creator.result.found?<div className="creator-result">
        <b>{creator.result.code}</b><button title="Copy creator code" aria-label="Copy creator code" onClick={()=>copy(creator.result!.code)}><Copy/></button>
        <span className={creator.result.active?'good':'bad'}>{creator.result.active?'Active':'Inactive'}</span>
        {creator.result.verified&&<small>Verified</small>}{creator.result.name&&<span>{creator.result.name}</span>}
      </div>:<p role="status">Creator code not found.</p>)}
    </section>
    <section>
      <h2>Island Analytics</h2>
      <form className="work-tools" onSubmit={island.submit}>
        <input aria-label="Island code" placeholder="1234-5678-9012" maxLength={24} value={island.value} onChange={e=>island.setValue(e.target.value)}/>
        <button className="primary" disabled={island.pending||!island.value.trim()}><Search/> Look Up Stats</button>
      </form>
      {island.error&&<p role="alert" className="bad">{island.error}</p>}
      {island.pending&&<p role="status">Loading island metrics…</p>}
      {island.result&&!found&&<p role="status">Island {island.result.code} not found. Check the code and try again.</p>}
      {found&&<>
        <div className="creator-result"><h3>{found.title}</h3>{found.creator&&<span>by {found.creator}</span>}
          <code>{found.code}</code><button title="Copy island code" aria-label="Copy island code" onClick={()=>copy(found.code)}><Copy/></button>
        </div>
        <small>Last full day · {found.date} UTC</small>
        <div className="island-metrics">{definitions.map(([key,label])=><article key={key}><b>{format(metrics?.[key])}</b><small>{label}</small></article>)}</div>
        {!Object.keys(metrics||{}).length&&<p role="status">Metrics are unavailable for this day.</p>}
        {(['d1','d7'] as const).some(k=>metrics?.[k]!==undefined)&&<small>{(['d1','d7'] as const).filter(k=>metrics?.[k]!==undefined).map(k=>
          k.slice(1)+'-day retention: '+new Intl.NumberFormat(undefined,{style:'percent',maximumFractionDigits:1}).format(metrics![k])).join(' · ')}</small>}
      </>}
    </section>
  </main>
}
