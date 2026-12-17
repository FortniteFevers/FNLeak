import {Search,House,Zap,Box,Layers,ShoppingBag,Music,Map,List,Swords,ChartColumn,Trophy,CodeXml,Activity,SlidersHorizontal,Terminal,PanelLeft, type LucideIcon} from 'lucide-react'

const groups: [string,[string,LucideIcon][]][] = [
  ['Create',[['Cosmetics',Zap],['Merger',Layers]]],
  ['Explore',[['Item Shop',ShoppingBag],['Jam Tracks',Music],['Weapons',Swords],['Map Viewer',Map],['Game Modes',List]]],
  ['Insights',[['Player Stats',ChartColumn],['Tournaments',Trophy],['Creator Code',CodeXml],['Epic Data',Box]]],
  ['Automation',[['Monitors',Activity]]]
]
export function Sidebar({count,commands,toggle,open,page,navigate}:{count?:number;commands:()=>void;page:string;navigate:(value:string)=>void;toggle:()=>void;open:(page:string)=>void}) {
  return <aside>
    <header><strong><img src="/FNLeak_Text.png" alt="FNLeak"/>CREATED BY FEVERS</strong><button className="sidebar-toggle" title="Toggle sidebar" onClick={toggle}><PanelLeft/></button></header>
    <nav>
      <button className={page==='Dashboard'?'active':''} title="Dashboard" aria-current={page==='Dashboard'?'page':undefined} onClick={()=>{navigate('Dashboard');document.querySelector('main')?.scrollTo({top:0,behavior:'instant'})}}><House/><span>Dashboard</span></button>
      {groups.map(([title,items])=><section key={title}><h3>{title}</h3>
        {items.map(([name,Icon])=><button key={name} className={page===name?'active':''}
          aria-current={page===name?'page':undefined}
          onClick={()=>navigate(name)} title={name}><Icon/><span>{name}</span>{name==='Cosmetics'&&count!=null&&<small title="New cosmetics">{count}</small>}</button>)}
      </section>)}
    </nav>
    <footer>
      <button title="Settings" className={page==='Settings'?'active':''} aria-current={page==='Settings'?'page':undefined} onClick={()=>open('Settings')}><SlidersHorizontal/><span>Settings</span></button>
      <button title="Console" className={page==='Console'?'active':''} aria-current={page==='Console'?'page':undefined} onClick={()=>open('Console')}><Terminal/><span>Console</span></button>
      <button className="side-search" aria-label="Search commands" title="Search commands (Cmd/Ctrl + K)" onClick={commands}><Search/></button>
    </footer>
  </aside>
}
