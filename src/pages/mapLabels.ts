export type Point=[string,number,number,boolean]
type Bounds={left:number;top:number;right:number;bottom:number}

export function placeMapLabels(points:Point[],selected:Point|undefined,markers:boolean,size:number,
  bounds:Bounds,project:(p:Point)=>{x:number;y:number},
  measure:(text:string,size:number)=>number){
  const placed:{point:Point;text:string;x:number;y:number;size:number;box:Bounds}[]=[]
  const sorted=[...points].sort((a,b)=>Number(b===selected)-Number(a===selected)||Number(a[3])-Number(b[3]))
  for(const point of sorted){
    const {x,y}=project(point)
    if(x<bounds.left||x>bounds.right||y<bounds.top||y>bounds.bottom)continue
    const fontSize=point[3]?Math.max(9,size-2):size
    const text=point[0].toUpperCase()
    const halfWidth=measure(text,fontSize)/2+3,halfHeight=fontSize/2+2
    if(halfWidth*2>bounds.right-bounds.left)continue
    const step=fontSize+6
    const offsets=markers?[step,-step,2*step,-2*step]:[0,step,-step,2*step,-2*step]
    let found=false
    for(const dy of offsets){
      const ty=y+dy
      if(ty-halfHeight<bounds.top||ty+halfHeight>bounds.bottom)continue
      for(const dx of [0,-step,step]){
        const tx=Math.max(bounds.left+halfWidth,Math.min(bounds.right-halfWidth,x+dx))
        const box={left:tx-halfWidth,top:ty-halfHeight,right:tx+halfWidth,bottom:ty+halfHeight}
        if(placed.some(({box:b})=>box.left<b.right+3&&box.right>b.left-3&&box.top<b.bottom+3&&box.bottom>b.top-3))continue
        placed.push({point,text,x:tx,y:ty,size:fontSize,box})
        found=true
        break
      }
      if(found)break
    }
  }
  return placed
}
