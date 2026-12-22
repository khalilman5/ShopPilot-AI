const $ = id => document.getElementById(id)
const icons = {
  chart:'M3 3v18h18M6 15l5-6 4 3 6-7M16 5h5v5',
  grid:'M3 3h7v7H3zM14 3h7v7h-7zM3 14h7v7H3zM14 14h7v7h-7z',
  upload:'M12 16V3m-5 5 5-5 5 5M4 14v6h16v-6',
  download:'M12 3v13m-5-5 5 5 5-5M4 15v5h16v-5',
  db:'M3 5a9 3 0 1 0 18 0 9 3 0 1 0-18 0v14a9 3 0 0 0 18 0V5M3 12a9 3 0 0 0 18 0',
  down:'m6 9 6 6 6-6',arrow:'M4 12h16m-6-6 6 6-6 6',
  store:'M4 10v11h16V10M2 9l2-6h16l2 6M2 9q2 5 5 0 2 5 5 0 2 5 5 0 2 5 5 0M9 21v-6h6v6',
  cube:'M12 2 3 7v10l9 5 9-5V7zM3 7l9 5 9-5M12 12v10M7 5l9 5',
  calendar:'M4 5h16v16H4zM8 3v4m8-4v4M4 10h16',
  pen:'M3 21l5-1L21 7l-4-4L4 16zM14 6l4 4',
  spark:'M10 4l2.4 6.6L19 13l-6.6 2.4L10 22l-2.4-6.6L1 13l6.6-2.4zM19 1v6m-3-3h6',
  layers:'m12 2 10 5-10 5L2 7zM2 12l10 5 10-5M2 17l10 5 10-5',
  reset:'M3 4v6h6M3 10a9 9 0 1 1 1 7',
  info:'M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0M12 11v6m0-10v.3',x:'M6 6l12 12M6 18 18 6'
}
document.querySelectorAll('[data-icon]').forEach(i=>i.innerHTML='<svg fill="none" viewBox="0 0 24 24" stroke="currentColor" stroke-linecap="round" stroke-linejoin="round" stroke-width="1.8" aria-hidden="true"><path d="'+icons[i.dataset.icon]+'"/></svg>')
const fmt = n=>n.toLocaleString('en-US',{maximumFractionDigits:2})
const dateAt=(start,days=0)=>new Date(Date.parse(start+'T00:00:00Z')+days*86400000)
const short=(d)=>d.toLocaleDateString('en-US',{month:'short',day:'numeric',timeZone:'UTC'})
const weekly=row=>Array.from({length:12},(_,i)=>row.daily.slice(i*7,i*7+7).reduce((a,b)=>a+b,0))
let data=[],selected,range=12,listMode=false,planToken=0
const settings={},defaults={stock:6,incoming:0,safety:3,pack:1}
const fields={stock:'Stock on hand',incoming:'Incoming stock',safety:'Safety stock',pack:'Units per pack'}
const driverNames={lag_1:'Last week’s sales',lag_2:'Sales 2 weeks ago',lag_3:'Sales 3 weeks ago',lag_4:'Sales 4 weeks ago',mean_4:'4-week average',mean_12:'12-week average',active_weeks_4:'Active weeks in 4',active_weeks_12:'Active weeks in 12',std_4:'4-week variability',std_12:'12-week variability',active_days_28:'Sales days in 28',change_4:'4-week change',peak_day_28:'Peak day in 28',days_since_sale:'Time since sale',recent_3_days:'Last 3 days',price_change:'Price change',relative_price:'Price vs. average'}
async function api(action,body){
  const response=await fetch('/api/'+action,body?{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)}:{})
  if(!response.headers.get('content-type')?.includes('json'))throw Error('Could not process the request. Check the local server.')
  const result=await response.json()
  if(!response.ok)throw Error(result.error||'Invalid input')
  return result
}
function openDialog(title,content){
  $('dialogTitle').textContent=title
  $('body').innerHTML=content
  $('problem').textContent=''
  $('modal').showModal()
}
$('close').onclick=()=>$('modal').close()
async function submit(button,operation){
  const text=button.textContent
  button.disabled=true;button.textContent='Running…';$('problem').textContent=''
  try{await operation();$('modal').close()}
  catch(e){$('problem').textContent=e.message}
  finally{button.disabled=false;button.textContent=text}
}
function load(rows,source,demo=false){
  if(!rows.length)throw Error('No products were found.')
  data=rows
  Object.keys(settings).forEach(k=>delete settings[k])
  data.forEach((r,i)=>settings[i]=demo?{...defaults}:{...defaults,stock:0,safety:0})
  $('search').value=''
  $('dataset').textContent=source
  $('store').replaceChildren(...Array.from(new Set(data.map(r=>r.store_id)),id=>new Option(id,id)))
  $('loading').hidden=true
  choose(demo?data.find(r=>r.item_id==='HOBBIES_1_004')||data[0]:data[0])
}
function choose(row){
  selected=row
  $('store').value=row.store_id
  $('item').replaceChildren(...data.filter(r=>r.store_id===row.store_id).map(r=>new Option(r.item_id,r.item_id)))
  $('item').value=row.item_id
  view(false)
}
$('store').onchange=()=>choose(data.find(r=>r.store_id===$('store').value))
$('item').onchange=()=>choose(data.find(r=>r.store_id===$('store').value&&r.item_id===$('item').value))
function view(list){
  if(!selected)return
  listMode=list
  $('single').hidden=list;$('list').hidden=!list;document.querySelector('.selectors').hidden=list
  $('one').classList.toggle('selected',!list);$('all').classList.toggle('selected',list)
  $('heading').textContent=list?'All products':'Demand forecast'
  if(list)return showList()
  const start=selected.week_start, end=dateAt(start,6)
  $('period').textContent=short(dateAt(start))+' – '+short(end)+', '+end.getUTCFullYear()+(selected.edited?' · Edited':'')
  $('units').textContent=selected.expected_units.toFixed(2)
  const last=weekly(selected)[11],pct=last?(selected.expected_units/last-1)*100:null
  $('comparison').innerHTML=pct===null?'No sales last week':'<b class="'+(pct<0?'decline':'')+'">'+(pct<0?'↘ ':pct>0?'↗ ':'')+Math.abs(pct).toFixed(1)+'%</b> vs last week'
  $('drivers').innerHTML=selected.drivers.slice(0,3).map(factor).join('')
  $('explanation').textContent=selected.explanation
  $('note').textContent=(selected.region_id?selected.region_id+'  ·  ':'')+'Sales stay on this computer'
  renderInputs()
  chart()
}
function factor(d){
  let v=d.value===null?'Missing':fmt(d.value)+' units'
  if(d.feature==='price_change'&&d.value!==null)v=fmt(d.value*100)+'%'
  if(d.feature==='relative_price'&&d.value!==null)v=fmt(d.value)+'×'
  if(d.feature.includes('days_')&&d.feature!=='recent_3_days')v=d.value>84?'>84 days':d.value+(d.value===1?' day':' days')
  if(d.feature.startsWith('active_weeks'))v=d.value+' weeks'
  if(v==='1 units')v='1 unit'
  const width=100*Math.abs(d.log_contribution)/(Math.abs(selected.drivers[0].log_contribution)||1)
  return '<div class="factor '+(d.log_contribution<0?'negative':'')+'"><b>'+driverNames[d.feature]+'</b><span class="measure">'+v+'</span><div class="track"><div style="width:'+width+'%"></div></div><span class="effect" title="Forecast multiplier">'+(d.log_contribution<0?'↓ ':d.log_contribution>0?'↑ ':'')+fmt(d.multiplier)+'×</span></div>'
}
$('more').onclick=()=>{
  openDialog('Forecast factors','<p>Starting from the model reference of <b>'+fmt(selected.reference_units)+' units</b>, multiplying all 17 factors gives <b>'+fmt(selected.expected_units)+' units</b>. Values shown are rounded.</p><p>Longer bars have more influence. Blue raises the forecast and orange lowers it.</p>'+selected.drivers.map(factor).join('')+'<p>SHAP explains the model’s estimate. Related signals can share influence. These values cannot establish why shoppers bought a product.</p>')
}
$('all').onclick=()=>view(true)
$('one').onclick=()=>view(false)
function showList(){
  const q=$('search').value.toLowerCase()
  const rows=data.filter(r=>[r.store_id,r.item_id,r.region_id||''].some(v=>v.toLowerCase().includes(q)))
  $('records').replaceChildren()
  $('count').textContent=rows.length+' of '+data.length+' store items'
  for(const r of rows){
    let tr=$('records').insertRow()
    for(const text of [r.store_id,r.item_id+(r.edited?' (edited)':''),r.region_id||'—',fmt(weekly(r)[11]),fmt(r.expected_units)])tr.insertCell().textContent=text
    tr.insertCell().innerHTML='<button class="link">Open →</button>'
    tr.onclick=()=>choose(r)
  }
}
$('search').oninput=showList
function chart(){
  if(listMode||!selected)return
  const area=$('plot'), w=area.clientWidth,h=area.clientHeight
  if(w<100)return
  const yvals=weekly(selected).slice(-range).concat([selected.expected_units])
  const high=Math.max(...yvals,1)
  const unit=Math.pow(10,Math.floor(Math.log10(high/4)))
  const tick=Math.max(1,[1,1.5,2,2.5,3,4,5,6,8,10].find(n=>n*unit*4>=high)*unit)
  const start=selected.week_start,pad=String(4*tick).length*7+14, step=(w-pad-36)/range
  const x=i=>pad+i*step,y=v=>h-31-(h-59)*v/(4*tick)
  const pts=yvals.map((v,i)=>[x(i),y(v)])
  const recent=pts[range-1],future=pts[range]
  const dates=yvals.map((v,i)=>short(dateAt(start,(i-range)*7)))
  const past=pts.slice(0,-1).map(p=>p.join(',')).join(' ')
  const l=recent[0],mid=(future[0]+l)/2
  let svg='<svg role="img" aria-label="Weekly sales '+yvals.slice(0,-1).join(', ')+'. Forecast '+fmt(selected.expected_units)+' units" width="'+w+'" height="'+h+'"><defs><linearGradient id="fill" x2="0" y2="1"><stop stop-color="#477bfd" stop-opacity=".21"/><stop offset="1" stop-color="#477bfd" stop-opacity=".015"/></linearGradient></defs>'
  svg+='<rect x="'+mid+'" y="8" rx="7" width="'+(w-mid)+'" height="'+(h-38)+'" fill="#fff5eb"/>'
  for(let j=0;j<=4;j++){
    const ypos=y(tick*j)
    svg+='<line x1="'+pad+'" y1="'+ypos+'" x2="'+w+'" y2="'+ypos+'" stroke="#dfe5ee" stroke-dasharray="4 4"/><text x="'+(pad-12)+'" y="'+(ypos+4)+'" text-anchor="end">'+fmt(tick*j)+'</text>'
  }
  svg+='<polygon points="'+pad+','+y(0)+' '+past+' '+l+','+y(0)+'" fill="url(#fill)"/><polyline points="'+past+'" stroke="#3566e9" stroke-width="3" stroke-linejoin="round" fill="none"/><polyline points="'+recent+' '+future+'" stroke="#ef782c" stroke-width="2.8" stroke-dasharray="5 4" fill="none"/>'
  const skip=w>680?1:w>400||range===6?2:3
  pts.forEach(([cx,cy],i)=>{
    const isNext=i===range
    if(isNext)svg+='<circle cx="'+cx+'" cy="'+cy+'" r="10" fill="#ff842e33"/>'
    svg+='<circle cx="'+cx+'" cy="'+cy+'" r="'+(isNext?5:3.8)+'" stroke="'+(isNext?'#ed7624':'#3466ed')+'" stroke-width="2.5" fill="white"/>'
    if(i%skip===0||isNext)svg+='<text x="'+cx+'" y="'+(h-6)+'" text-anchor="middle">'+dates[i]+'</text>'
  })
  const bw=Math.max(51,fmt(selected.expected_units).length*8+12),bx=Math.min(w-bw/2,future[0])
  svg+='<rect x="'+(bx-bw/2)+'" y="'+(future[1]-29)+'" width="'+bw+'" height="20" rx="5" fill="#dc641e"/><text class="callout" x="'+bx+'" y="'+(future[1]-15)+'" text-anchor="middle">'+fmt(selected.expected_units)+'</text>'
  pts.forEach(([cx],i)=>svg+='<rect data-col="'+i+'" x="'+(cx-step/2)+'" y="0" width="'+step+'" height="'+h+'" fill="transparent"/>')
  area.innerHTML=svg+'</svg><div id="tip" hidden></div>'
  area.onpointermove=e=>{
    const i=e.target.dataset.col
    $('tip').hidden=i===undefined
    if(i!==undefined){
      $('tip').textContent=dates[i]+' · '+fmt(yvals[i])+' units'
      $('tip').style.left=Math.max(0,Math.min(pts[i][0]-50,w-$('tip').offsetWidth))+'px'
    }
  }
  area.onpointerleave=()=>$('tip').hidden=true
}
window.addEventListener('resize',chart)
for(const [id,n] of [['six',6],['twelve',12]])$(id).onclick=()=>{
  range=n;$('six').classList.toggle('current',n===6);$('twelve').classList.toggle('current',n===12);chart()
}
for(const [key,title] of Object.entries(fields)){
  const row=document.createElement('div')
  row.className='field'
  row.innerHTML='<label for="'+key+'">'+title+'</label><div class="step"><button aria-label="Decrease '+title+'">−</button><input id="'+key+'" type="number" min="'+(key==='pack'?1:0)+'" max="1000000000" step="1" required><button aria-label="Increase '+title+'">+</button></div>'
  $('fields').appendChild(row)
  const input=$(key)
  input.oninput=updatePlan
  row.querySelectorAll('button').forEach((b,i)=>b.onclick=()=>{
    if(i)input.stepUp();else input.stepDown()
    updatePlan()
  })
}
function renderInputs(){
  for(const key of Object.keys(fields))$(key).value=settings[data.indexOf(selected)][key]
  updatePlan()
}
$('reset').onclick=()=>{
  settings[data.indexOf(selected)]={stock:0,incoming:0,safety:0,pack:1}
  renderInputs()
}
let adviceVersion=0, planInputs=null
const askLabel=$('ask').querySelector('span')
const decisions={
  en:n=>n?'Suggested order: '+fmt(n)+' units':'No extra stock needed this week',
  fr:n=>n?'Commande conseillée : '+fmt(n)+' unités':'Aucun réapprovisionnement nécessaire cette semaine',
  ar:n=>n?'الكمية المقترحة للطلب: '+fmt(n)+' وحدة':'لا حاجة إلى طلب إضافي هذا الأسبوع',
  ary:n=>n?'الكمية اللي نقترحو تطلب: '+fmt(n)+' وحدة':'ما محتاجش تزيد فالستوك هاد السيمانة'
}
function clearAdvice(){
  adviceVersion++
  $('response').hidden=true
  $('response').removeAttribute('lang')
  $('response').dir='auto'
  $('decision').textContent=''
  $('tipText').textContent=''
  $('modelLabel').textContent='Qwen 2.5 · Local Ollama API'
  $('ask').disabled=!planInputs
  askLabel.textContent='Get recommendation'
}
$('language').onchange=clearAdvice
$('ask').onclick=async()=>{
  if(!planInputs)return
  const version=++adviceVersion,language=$('language').value
  $('ask').disabled=true
  askLabel.textContent='Reviewing your plan…'
  $('response').hidden=true
  $('modelLabel').textContent='Running Qwen locally. The first response may take a minute.'
  try{
    const result=await api('recommend',{...planInputs,language,recent:weekly(selected).slice(-4)})
    if(version!==adviceVersion)return
    const ai=result.source==='ollama'
    $('decision').textContent=decisions[language](result.plan.quantity)
    $('response').lang=language
    $('response').dir=['ar','ary'].includes(language)?'rtl':'ltr'
    $('tipText').dir='auto'
    $('tipText').textContent=ai?result.advice:result.message
    if(!ai)$('modelLabel').textContent='Planner only · AI unavailable'
    else $('modelLabel').textContent=result.wording==='localized'
      ?'Qwen selected the action · Darija wording from ShopPilot'
      :'AI advice by Qwen 2.5 · Quantity from planner'
    askLabel.textContent=ai?'Review again':'Retry recommendation'
  }catch(error){
    if(version!==adviceVersion)return
    $('modelLabel').textContent='AI unavailable · Your restock plan is unchanged.'
    $('decision').textContent=''
    $('tipText').textContent=error.message
    askLabel.textContent='Retry recommendation'
  }finally{
    if(version===adviceVersion){
      $('response').hidden=false
      $('ask').disabled=false
    }
  }
}
async function updatePlan(){
  const token=++planToken,values={}
  planInputs=null
  clearAdvice()
  $('planError').textContent=''
  try{
    for(const key of Object.keys(fields)){
      if(!$(key).validity.valid)throw Error('Enter whole units. A pack must contain at least one unit.')
      values[key]=$(key).valueAsNumber
    }
    settings[data.indexOf(selected)]=values
    const expected=selected.expected_units
    const plan=await api('plan',{...values,expected})
    if(token!==planToken)return
      planInputs={...values,expected}
      $('ask').disabled=false
    $('qty').textContent=fmt(plan.quantity)
    $('packs').textContent=plan.quantity?(values.pack===1?'Replenish this week':fmt(plan.packs)+' packs of '+fmt(values.pack)):'No restock needed'
    $('available').textContent=fmt(plan.available)+' units'
    $('left').textContent=fmt(plan.remaining)+' units'
    $('math').textContent=fmt(expected)+' forecast + '+fmt(values.safety)+' safety stock − '+fmt(plan.available)+' available = '+fmt(Math.max(0,expected+values.safety-plan.available))+' units needed before pack rounding.'
  }catch(e){
    if(token!==planToken)return
    for(const id of ['qty','packs','available','left','math'])$(id).textContent='—'
    $('planError').textContent=e.message
  }
}
$('edit').onclick=()=>{
  openDialog('Edit sales history','<p>Units sold each day for <b id="editing"></b>. Changes affect this session only. Prices stay fixed.</p><div class="scroll"><table><thead><tr><th>Week of</th><th>Mon</th><th>Tue</th><th>Wed</th><th>Thu</th><th>Fri</th><th>Sat</th><th>Sun</th></tr></thead><tbody id="days"></tbody></table></div><div class="spread"><button class="outline" id="restore">Restore original</button><button id="run" class="solid">Run forecast</button></div>')
  $('editing').textContent=selected.item_id
  for(let i=0;i<12;i++){
    const tr=$('days').insertRow()
    tr.insertCell().textContent=short(dateAt(selected.week_start,i*7-84))
    for(let j=0;j<7;j++){
      const k=i*7+j
      tr.insertCell().innerHTML='<input type="number" min="0" required step="any" value="'+selected.daily[k]+'" aria-label="'+short(dateAt(selected.week_start,k-84))+'">'
    }
  }
  const cells=Array.from($('days').querySelectorAll('input')),original=selected.original||selected.daily
  $('restore').onclick=()=>cells.forEach((input,i)=>input.value=original[i])
  $('run').onclick=()=>submit($('run'),async()=>{
    if(cells.some(cell=>!cell.validity.valid))throw Error('Enter zero or a positive value for each day.')
    const {store_id,item_id,region_id,week_start,prices}=selected
    const daily=cells.map(cell=>cell.valueAsNumber)
    const updated=await api('edit',{store_id,item_id,region_id,start:week_start,prices,daily})
    Object.assign(selected,updated,{original,edited:daily.some((v,i)=>original[i]!==v)})
    view(false)
  })
}
$('source').onclick=$('upload').onclick=()=>{
  openDialog('Sales data','<p>Use a UTF-8 CSV with one row per product, store and day. Include 84 consecutive days before a Monday. Record zero sales explicitly.</p><p>Required columns are <b>store_id, item_id, date, units</b>. Price and region_id are optional. Dates use YYYY-MM-DD.</p><a href="/template">Download CSV template ↓</a><label>Sales history<input type="file" id="file" accept=".csv,text/csv"></label><label>Forecast start (Monday, optional)<input type="date" id="start"></label><p>Leave the date blank to use the latest complete week of sales. Importing replaces the current session. Up to 12 MB and 2,000 store items.</p><div class="spread"><button class="outline" id="demo">Load M5 sample</button><button class="solid" id="process">Run forecast</button></div>')
  $('demo').onclick=()=>submit($('demo'),async()=>load(await api('demo'),'M5 sample',true))
  $('process').onclick=()=>submit($('process'),async()=>{
    const file=$('file').files[0]
    if(!file)throw Error('Choose a CSV file first.')
    if(file.size>12*1024*1024)throw Error('Please choose a CSV under 12 MB.')
    load(await api('upload',{csv:await file.text(),start:$('start').value}),file.name)
  })
}
$('export').onclick=()=>{
  if(!data.length)return
  const rows=[['store_id','item_id','region_id','week_start','expected_units','sales_edited','reference_units','explanation','contributions_json']]
  for(const r of data)rows.push([r.store_id,r.item_id,r.region_id,r.week_start,r.expected_units,!!r.edited,r.reference_units,r.explanation,JSON.stringify(r.drivers)])
  const csv=rows.map(row=>row.map(value=>{
    let s=String(value??'')
    if(/^[\s]*[=+@-]/.test(s))s="'"+s
    return '"'+s.replaceAll('"','""')+'"'
  }).join(',')).join('\r\n')
  const a=document.createElement('a')
  a.download='ShopPilot-'+data[0].week_start+'.csv'
  a.href=URL.createObjectURL(new Blob(['\ufeff',csv],{type:'text/csv;charset=utf-8'}))
  a.click();setTimeout(()=>URL.revokeObjectURL(a.href),1000)
}
api('demo').then(rows=>load(rows,'M5 sample',true)).catch(e=>$('loading').textContent=e.message)

