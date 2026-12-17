export type ComparableOffer={offer?:string;name:string;price:number;items:{id:string}[]}
export type Change<T>={key:string;section:string;offer:T;before?:number}

export function compareOffers<T extends ComparableOffer>(
  current:{name:string;items:T[]}[], baseline:{name:string;items:T[]}[],
){
  function index(sections:{name:string;items:T[]}[]){
    const map=new Map<string,Change<T>>()
    for(const section of sections){
      for(const offer of section.items){
        const ids=offer.items.map(item=>item.id.toLowerCase()).sort()
        const key=offer.offer?'id:'+offer.offer.toLowerCase():JSON.stringify([offer.name.toLowerCase(),ids])
        if(!map.has(key))map.set(key,{key,section:section.name,offer})
      }
    }
    return map
  }
  const next=index(current),old=index(baseline)
  const added:Change<T>[]=[],removed:Change<T>[]=[],repriced:Change<T>[]=[]
  for(const [key,row] of next){
    const previous=old.get(key)
    if(!previous)added.push(row)
    else if(row.offer.price!==previous.offer.price)repriced.push({...row,before:previous.offer.price})
  }
  for(const [key,row] of old)if(!next.has(key))removed.push(row)
  return {added,removed,repriced}
}
