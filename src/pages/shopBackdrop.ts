import {useLayoutEffect,type RefObject} from 'react'

export function useShopBackdrop(scrollRef:RefObject<HTMLDivElement|null>, sceneKey:string){
  useLayoutEffect(()=>{
    const scroll=scrollRef.current
    const lanes=scroll?.querySelector<HTMLElement>('.shop-lanes')
    const stage=scroll?.previousElementSibling
    if(!scroll||!lanes||!stage?.classList.contains('shop-backdrops'))return
    const sections=Array.from(lanes.querySelectorAll<HTMLElement>('[data-shop-section]'))
    const layers=Array.from(stage.querySelectorAll<HTMLElement>('.shop-backdrop'))
    if(!sections.length)return

    const reduced=window.matchMedia('(prefers-reduced-motion: reduce)')
    let frame=0, height=0, lastScroll=0, edges:number[]=[]
    let shown=new Set<number>()
    function paint(){
      frame=0
      if(!height||!scroll)return
      const offset=Math.max(0,Math.min(lastScroll,scroll.scrollTop))
      // Move the reading point to the top/bottom near the ends so even short
      // first and last sections get their own backdrop.
      const edgeDistance=Math.max(1,height*.35)
      const fromStart=Math.min(1,offset/edgeDistance)
      const fromEnd=1-Math.min(1,(lastScroll-offset)/edgeDistance)
      const focus=offset+height*(.34*fromStart+.66*fromEnd*fromStart)
      const next=edges.findIndex((edge,i)=>i>0&&edge>focus)
      let base=next<0?edges.length-1:next-1
      let blend=0
      if(!reduced.matches&&lastScroll>0){
        for(const boundary of [base,base+1]){
          if(boundary<=0||boundary>=edges.length)continue
          const edge=edges[boundary]
          const span=Math.min(height*.16,(edge-edges[boundary-1])/2,
            ((edges[boundary+1]??lastScroll+height)-edge)/2)
          if(span<=0||Math.abs(focus-edge)>=span)continue
          base=boundary-1
          const t=(focus-edge+span)/(2*span)
          blend=t*t*(3-2*t)
          break
        }
      }
      // Prepare only the nearby backgrounds, not every image in the rotation.
      const nearby=new Set<number>()
      for(let i=Math.max(0,base-1);i<=Math.min(layers.length-1,base+2);i++){
        const layer=layers[i]
        layer.dataset.prepared=''
        layer.style.opacity=String(i===base?1:i===base+1?blend:0)
        nearby.add(i)
      }
      for(const i of shown)if(!nearby.has(i)){
        layers[i].style.opacity='0'
        delete layers[i].dataset.prepared
      }
      shown=nearby
    }
    function queue(){if(!frame)frame=requestAnimationFrame(paint)}
    function measure(){
      if(!scroll||!lanes)return
      height=scroll.clientHeight
      lastScroll=Math.max(0,scroll.scrollHeight-height)
      const start=lanes.getBoundingClientRect().top
      edges=sections.map(section=>section.getBoundingClientRect().top-start)
      queue()
    }
    const observer=new ResizeObserver(measure)
    observer.observe(scroll)
    observer.observe(lanes)
    scroll.addEventListener('scroll',queue,{passive:true})
    reduced.addEventListener('change',queue)
    measure()
    return ()=>{
      observer.disconnect()
      scroll.removeEventListener('scroll',queue)
      reduced.removeEventListener('change',queue)
      cancelAnimationFrame(frame)
      for(const i of shown){
        layers[i].style.opacity='0'
        delete layers[i].dataset.prepared
      }
    }
  },[scrollRef,sceneKey])
}
