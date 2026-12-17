import { useEffect, useState } from 'react'

export type Story = {title:string; body:string; url:string}
type Feeds = {
  modes: {names:string[]; start?:string}
  season: {start?:string; name:string; end:string}
  cosmetics: {detail:string; count:number; version:string}
  art: {notice:string; images:Record<string,string>; event:string}
  shop: {listings:Record<string,import('./cosmeticData').Listing>; offers:number; prices:string; returns:[number,string][]; fresh:number; rarities:string; leaving:number; moves:{since:string; count:number; sale:number; down:number; up:number}}
  keys: {version:string; main:string; paks:{name:string; key:string|null; files:number}[]}
  status: {services:{name:string; status:string}[]; note:string}
  news: Story[]
}
const sources = ['season','cosmetics','art','shop','keys','status','news','modes'] as const

export function useDashboard(auto:boolean) {
  const [data,setData] = useState<Partial<Feeds>>({})
  const [failed,setFailed] = useState<string[]>([])
  const [pending,setPending] = useState<string[]>([])
  const [attempt,reload] = useState(0)
  const [checked,setChecked] = useState('')
  const refresh = () => reload(n=>n+1)
  useEffect(()=>{
    if(!auto) return
    const timer = setInterval(refresh, 15*60*1000)
    return ()=>clearInterval(timer)
  },[auto])
  useEffect(()=>{
    const controller = new AbortController()
    const {signal} = controller
    setFailed([])
    setPending([...sources])
    Promise.all(sources.map(async key=>{
      try {
        const response = await fetch('/api/'+key,{signal})
        if(!response.ok) throw Error()
        const value = await response.json()
        if(!signal.aborted) setData(old=>({...old,[key]:value}))
      } catch {
        if(!signal.aborted) setFailed(list=>[...list,key])
      } finally {
        if(!signal.aborted) setPending(list=>list.filter(k=>k!==key))
      }
    })).then(()=>{
      if(!signal.aborted) setChecked(new Date().toLocaleTimeString())
    })
    return ()=>controller.abort()
  },[attempt])
  return {data,failed,pending,checked,refresh,sources}
}
