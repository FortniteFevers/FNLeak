type Layout = {cols:number;gap:number;scale:number;bg:string;title:string;mark:string}

export function drawMerge(canvas:HTMLCanvasElement,images:HTMLImageElement[],layout:Layout,fit?:number){
  const {cols,gap,scale,bg,title,mark}=layout
  const first=images[0]
  const w=Math.max(1,Math.round(Math.min(1800,first.naturalWidth)*scale/100))
  const h=Math.max(1,Math.round(w*first.naturalHeight/first.naturalWidth))
  const n=Math.min(cols,images.length),rows=Math.ceil(images.length/n)
  const width=n*w+(n+1)*gap
  const titleSize=Math.max(12,Math.round(Math.min(width*.17,Math.max(w*.18,width*.06))))
  const inset=Math.max(gap,Math.round(titleSize*.32))
  const top=title?Math.round(titleSize*1.55)+2*inset:0
  const bottom=mark?40:0
  const height=top+bottom+rows*h+(rows+1)*gap
  if(!fit&&(width*height>25_000_000||Math.max(width,height)>16000))
    throw new Error('Export is too large. Reduce scale or select fewer images.')
  const ratio=fit?Math.min(1,fit/Math.max(width,height)):1
  canvas.width=Math.max(1,Math.round(width*ratio))
  canvas.height=Math.max(1,Math.round(height*ratio))
  const ctx=canvas.getContext('2d')
  if(!ctx)throw new Error('Could not allocate the image canvas.')
  ctx.scale(canvas.width/width,canvas.height/height)
  ctx.fillStyle=bg;ctx.fillRect(0,0,width,height)
  if(title){
    ctx.fillStyle='#17181b';ctx.fillRect(0,0,width,top)
    ctx.fillStyle='white';ctx.font=titleSize+'px Burbank, system-ui'
    ctx.textBaseline='middle'
    ctx.fillText(title,inset,top/2,Math.max(1,width-2*inset))
  }
  images.forEach((img,i)=>{
    const factor=Math.min(w/img.naturalWidth,h/img.naturalHeight),iw=img.naturalWidth*factor,ih=img.naturalHeight*factor
    ctx.drawImage(img,gap+(i%n)*(w+gap)+(w-iw)/2,top+gap+Math.floor(i/n)*(h+gap)+(h-ih)/2,iw,ih)
  })
  if(mark){
    ctx.fillStyle='white';ctx.font='16px system-ui';ctx.textBaseline='alphabetic'
    ctx.fillText(mark,12,height-14,Math.max(1,width-24))
  }
  return {width,height}
}
