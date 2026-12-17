export type Cosmetic = {
  variants:boolean; id:string; name:string; kind:string; type:string; rarity:string; tier:string; added:string; set:string
}
export type Listing = {price:number; bundle:string; out:string}
export type Pool = {items:Cosmetic[]; patch:string}
export type Detail = {token:string; watched:boolean; canPost:boolean; description:string; intro?:{chapter:string;season:string}; styles:{name:string;image:string}[]}
export type Batch = {id:string; state:string; stopping?:boolean; stage?:string; total:number; done:number; failed:number; cards:{id:string;token:string}[]; merged?:string}
export const types = [
  ['','All'],['outfit','Outfits'],['backpack','Backs'],['pickaxe','Pickaxes'],['glider','Gliders'],
  ['emote','Emotes'],['wrap','Wraps'],['spray','Sprays'],['loadingscreen','Screens'],['music','Music'],
  ['shoe','Kicks'],['contrail','Trails'],['emoji','Emoji'],['banner','Banners'],['sidekick','Pets']
]
export const sorts = ['Newest','Oldest','A-Z','Type','Rarity']
const ranks = ['mythic','legendary','epic','rare','uncommon','common']
const kindOrder = new Map(types.map(([kind],i)=>[kind,i]))
export const sourceName = (s:string)=>s==='new'?'All new cosmetics':s==='everything'?'Everything':'Pak '+s.slice(8)
export const imageUrl = (token:string)=>'/api/cards/file/'+token
export const settings = ()=>({
  style:localStorage.cardStyle||'new', watermark:localStorage.watermark||'',
  merge:localStorage.merge!=='off', showSource:localStorage.sourceTag!=='off'
})

export async function request<T>(path:string, body?:unknown):Promise<T>{
  const result=await fetch('/api/cards/'+path,body===undefined?{}:{
    method:'POST',headers:{'X-FNLeak':'dashboard','Content-Type':'application/json'},body:JSON.stringify(body)
  })
  if(!result.ok) throw Error('Request failed: '+path)
  return result.json()
}

const pools = new Map<string,{time:number;data:Promise<Pool>}>()
export function load(source:string){
  const cached=pools.get(source)
  if(cached&&Date.now()-cached.time<900000)return cached.data
  const data=request<Pool>('source/'+source).catch(err=>{pools.delete(source);throw err})
  pools.set(source,{time:Date.now(),data})
  return data
}

export function filter(items:Cosmetic[], text:string,kinds:string[],rarity:string,sort:string){
  const q=text.trim().toLowerCase()
  const results=items.filter(c=>{
    if(kinds.length&&!kinds.includes(c.kind)||rarity&&c.rarity!==rarity)return false
    if(q.startsWith('id:'))return c.id.toLowerCase()===q.slice(3).trim()
    return !q||[c.name,c.id,c.set].some(s=>s.toLowerCase().includes(q))
  })
  return results.sort((a,b)=>{
    if(q){
      const difference=Number(b.name.toLowerCase().startsWith(q))-Number(a.name.toLowerCase().startsWith(q))
      if(difference)return difference
    }
    if(sort==='Newest')return b.added.localeCompare(a.added)
    if(sort==='Oldest')return a.added.localeCompare(b.added)
    const kind=(kindOrder.get(a.kind)??99)-(kindOrder.get(b.kind)??99)
    const rank=ranks.indexOf(a.rarity)-ranks.indexOf(b.rarity)
    const name=a.name.localeCompare(b.name)
    if(sort==='Type')return kind||rank||name
    if(sort==='Rarity')return rank||a.tier.localeCompare(b.tier)||kind||name
    return name
  })
}

export function counts(items:Cosmetic[]){
  const kinds=new Map<string,number>()
  const rarities=new Map<string,string>()
  for(const c of items){
    kinds.set(c.kind,(kinds.get(c.kind)||0)+1)
    rarities.set(c.rarity,c.tier)
  }
  const tiers=[...rarities].sort(([a],[b])=>ranks.indexOf(b)-ranks.indexOf(a))
  const breakdown=[...kinds].sort((a,b)=>b[1]-a[1]).slice(0,3).map(([k,n])=>n+' '+(types.find(t=>t[0]===k)?.[1]||k)).join(' · ')
  return {kinds,tiers,breakdown}
}
