export async function local<T>(path:string,body?:BodyInit){
  const r=await fetch('/api/'+path,body===undefined?undefined:{method:'POST',headers:{'X-FNLeak':'dashboard'},body})
  if(!r.ok){
    const error=await r.json().catch(()=>null)
    throw new Error(error?.error||'Request failed. Please try again.')
  }
  return r.json() as Promise<T>
}
export function canvasBlob(canvas:HTMLCanvasElement,type='image/png'){
  return new Promise<Blob>((resolve,reject)=>canvas.toBlob(b=>b?resolve(b):reject(new Error('Image encoding failed')),type,.92))
}
export async function decode(src:string){
  const img=new Image()
  img.src=src
  await img.decode()
  return img
}
export function copyImage(src:string){
  const png=decode(src).then(img=>{
    const c=document.createElement('canvas');c.width=img.width;c.height=img.height
    c.getContext('2d')!.drawImage(img,0,0)
    return canvasBlob(c)
  })
  return navigator.clipboard.write([new ClipboardItem({'image/png':png})])
}
