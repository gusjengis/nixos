// Deploy this and circadian-override.js together, then run in zone-configurator.
// Requires the existing Climate dashboard, shared time helpers, MQTT and Adaptive Lighting profiles.
// Defaults seed newly created helpers only. Home Assistant owns subsequent edits.
const WebSocket = require('ws');
const {once} = require('events');
const override = require('./circadian-override');
const token = process.env.HA_LONG_LIVED_TOKEN;
const url = '127.0.0.1:8123/api/';
const dashboard = 'dashboard-climate';
const id = 'shared_wake_time_adaptive_lighting';
const wake = 'input_datetime.wake_time', bed = 'input_datetime.sleep_time';
const profiles = ['switch.adaptive_lighting_day_night_cycle','switch.adaptive_lighting_lamps'];
// label, unit, minimum, maximum, step, initial value
const controls = {
  morning_ramp: ['Light ramp before wake','min',0,120,5,30],
  wind_down_duration: ['Wind-down duration','min',0,480,5,60],
  sunset_lead: ['Sunset before sleep','min',0,480,5,180],
  transition: ['Light and display fade','min',5,180,5,60],
  golden: ['Golden hour at each end','min',0,180,5,60],
  dawn: ['Twilight before wake','min',0,180,5,30],
  dusk: ['Twilight after sunset','min',0,180,5,60],
  day_gain: ['Day brightness','%',10,100,1,100],
  night_gain: ['Evening brightness','%',10,100,1,70],
  day_kelvin: ['Day white point','K',2000,6500,50,6500],
  night_kelvin: ['Evening white point','K',2000,6500,50,4500],
  lamp_level: ['Lamp brightness','%',1,100,1,65],
  ceiling_day: ['Overheads by day','%',1,100,1,100],
  ceiling_night: ['Overheads at night','%',1,100,1,1],
  white_day: ['Day white point','K',2000,6500,50,5500],
  white_night: ['Evening white point','K',2000,6500,50,2000],
};
const keys = Object.keys(controls);
// Wind-down duration belongs to computer lockout, not the lighting schedule.
const lightingKeys = keys.filter(k=>k!=='wind_down_duration');
const entity = key => 'input_number.circadian_'+key;
const num = key => `(states('${entity(key)}') | int)`;
const val = key => `{{ ${num(key)} }}`;
const sunrise = `states('${wake}')`;
const sunset = `(today_at(states('${bed}')) - timedelta(minutes=${num('sunset_lead')})).strftime('%H:%M:%S')`;
// Seconds on the virtual wall clock; phase selection must follow Set time too.
const phase = `{% set w = state_attr('${wake}', 'timestamp') | float(0) %}
{% set span = ((state_attr('${bed}', 'timestamp') | float(0))-w)%86400 - 60*${num('sunset_lead')} %}
{% set elapsed = (now().hour*3600 + now().minute*60 + now().second + ${override.offset} - w + 60*${num('morning_ramp')})%86400 %}
{{ elapsed < span/2 + 60*${num('morning_ramp')} }}`;
const rampWindow = `{{ ((now().hour*3600 + now().minute*60 + now().second -
  (state_attr('${wake}', 'timestamp') | float(0)) + 60*${num('morning_ramp')}) % 86400) < 60 }}`;
const valid = `{% set w = state_attr('${wake}', 'timestamp') %}
{% set b = state_attr('${bed}', 'timestamp') %}
{% if w is number and b is number and ${lightingKeys.map(k=>`is_number(states('${entity(k)}'))`).join(' and ')} %}
{% set span = (b-w)%86400 - 60*${num('sunset_lead')} %}
{{ span > 120 * [${num('transition')},${num('golden')}] | max
   and 86400-span > 60*(${num('dawn')}+${num('dusk')})
    and 86400-span > 120*${num('transition')}
    and 86400-span > 60*(${num('transition')}+${num('morning_ramp')})
   and ${num('white_day')} >= ${num('white_night')}
   and ${num('ceiling_day')} >= ${num('ceiling_night')} }}
{% else %}false{% endif %}`;
const lighting = override.build(profiles);
const payload = `{{ dict(rise=${sunrise}, sunset=${sunset}, override=${override.raw}, ${['transition','golden','dawn','dusk','day_gain','night_gain','day_kelvin','night_kelvin'].map(k=>`${k}=${num(k)}`).join(', ')}) | to_json }}`;
const automation = {
  id, alias:'Shared Wake Time - Adaptive Lighting', mode:'restart',
  description:'Apply the Circadian Rhythm dashboard to lighting and publish the virtual day to screens.',
  triggers:[{trigger:'state',entity_id:[wake,bed,override.state,...lightingKeys.map(entity)]}, {trigger:'homeassistant',event:'start'},
    {trigger:'template',value_template:phase},
    {trigger:'template',value_template:phase.replace('{{ elapsed <', '{{ elapsed >=')},
    ...[{from:'unavailable'},{from:'unknown'},{to:'on'}].map(t=>({trigger:'state',entity_id:profiles,...t}))],
  conditions:[{condition:'template',value_template:valid}],
  actions:[{variables:{morning:phase}},...profiles.map((profile,i)=>({action:'adaptive_lighting.change_switch_settings',data:{
    entity_id:profile,use_defaults:'current',include_config_in_attributes:true,
    sunrise_time:`{{ ${override.shift(sunrise)} }}`,max_sunrise_time:`{{ ${override.shift(sunrise)} }}`,sunrise_offset:0,
    sunset_time:`{{ ${override.shift(sunset)} }}`,min_sunset_time:`{{ ${override.shift(sunset)} }}`,sunset_offset:0,
    brightness_mode:'linear',
    // Zero-length interpolation divides by zero in AL 1.31; use one second for disabled ramp.
    brightness_mode_time_light:`{{ (0 if ${num('morning_ramp')} > 0 else 1) if morning else 60 * ${num('transition')} }}`,
    brightness_mode_time_dark:`{{ 60 * ${num('morning_ramp')} if morning else 0 }}`,
    // Warm wake, then AL's solar curve reaches day white at virtual midday.
    min_color_temp:`{{ [4000, ${num('white_day')}] | min if morning else ${num('white_night')} }}`,max_color_temp:val('white_day'),
    min_brightness:i?`{{ 1 if morning and ${num('morning_ramp')} > 0 else ${num('lamp_level')} }}`:val('ceiling_night'),
    max_brightness:val(i?'lamp_level':'ceiling_day')
  }})),{action:'mqtt.publish',data:{topic:'home/circadian/day',payload,retain:true,qos:1}}]
};
const morningAutomation = {
  id:'1791255205612',alias:'Turn On Bedroom Lights In Morning',mode:'single',
  description:'Start bedroom dawn ramp before shared Wake time. Keep wake-time turn-on as a fallback.',
  triggers:[{trigger:'template',value_template:rampWindow},{trigger:'time',at:wake}],
  conditions:[{condition:'template',value_template:valid}],
  actions:[
    {action:'automation.trigger',data:{entity_id:'automation.'+id,skip_condition:false}},
    {action:'light.turn_on',target:{entity_id:'light.bedroom'},data:{}}
  ]
};

const group = (title,icon,rows) => ({type:'entities',title,icon,show_header_toggle:false,
  entities:rows.map(k=>controls[k]?{entity:entity(k),name:controls[k][0]}:k)});
const applied = profiles.map((p,i)=>`{% set c = state_attr('${p}', 'configuration') or {} %}
**${i?'Lamps':'Overheads'}** · {{ states('${p}') }} · {{ today_at(c.sunrise_time).strftime('%-I:%M %p') if c.get('sunrise_time') else '—' }} → {{ today_at(c.sunset_time).strftime('%-I:%M %p') if c.get('sunset_time') else '—' }}`).join('\n\n');
const sections = [
  lighting.cards,
  [group('Daily schedule','mdi:weather-sunset',[wake,bed,'morning_ramp','wind_down_duration','sunset_lead','transition']),
   {type:'markdown',content:`**Adaptive Lighting · sunrise → sunset**\n${applied}\n\n{% set ok %}${valid}{% endset %}{% if ok | trim | lower != 'true' %}**Not applied:** Check for overlapping fades or twilight, and keep overhead brightness and light temperature higher by day.{% endif %}`}],
  [group('Displays','mdi:monitor',['day_gain','night_gain','day_kelvin','night_kelvin']),
   {type:'markdown',content:'6500 K keeps native colors. Brightness adjusts software gain. Morning fade starts at wake. Evening fade ends at sunset.'}],
  [group('Room lighting','mdi:lamps',['lamp_level','ceiling_day','ceiling_night','white_day','white_night'])],
  [group('Wallpapers','mdi:image-multiple',['golden','dawn','dusk']),
   {type:'markdown',content:'Golden images follow wake and precede sunset. Twilight frames the outside of those windows.'}]
].map(cards=>({type:'grid',cards:cards.map(c=>({...c,grid_options:{columns:'full',rows:'auto'}}))}));

async function api(path,body) {
  const r=await fetch('http://'+url+path,{method:body?'POST':'GET',body:JSON.stringify(body),headers:{Authorization:'Bearer '+token,'Content-Type':'application/json'}});
  if(!r.ok) throw Error(`${path}: ${r.status} ${(await r.text()).slice(0,300)}`);
  return r.json();
}
async function main(){
  const socket=new WebSocket('ws://'+url+'websocket');
  const recv=async()=>JSON.parse((await once(socket,'message'))[0]);
  let n=0;
  async function call(type,data={}){
    socket.send(JSON.stringify({type,id:++n,...data}));
    const r=await recv();
    if(!r.success)throw Error(type+': '+JSON.stringify(r.error));
    return r.result;
  }
  try {
    await recv(); socket.send(JSON.stringify({type:'auth',access_token:token}));
    if((await recv()).type!=='auth_ok')throw Error('HA authentication failed');
    const dash=(await call('lovelace/dashboards/list')).find(d=>d.url_path===dashboard);
    const config=await call('lovelace/config',{url_path:dashboard});
    const view=config.views[0];
    if(!dash || !view.sections)throw Error('Expected Climate sections view');
    const resources=await call('lovelace/resources');
    for(const file of ['circadian-light-card.js','daily-target-card.js']){
      const resourceUrl='/local/'+file+'?v='+require('crypto').createHash('sha256')
        .update(require('fs').readFileSync(__dirname+'/'+file)).digest('hex').slice(0,12);
      const resource=resources.find(r=>r.url.split('?')[0]==='/local/'+file);
      await call(resource?'lovelace/resources/update':'lovelace/resources/create',
        {...(resource?{resource_id:resource.id}:{}),url:resourceUrl,res_type:'module'});
    }
    const existing=await call('input_number/list');
    for(const k of keys){
      if(existing.some(h=>'input_number.'+h.id===entity(k))) continue;
      const [,unit,min,max,step,value]=controls[k];
      const h=await call('input_number/create',{name:'Circadian '+k.replaceAll('_',' '),min,max,step,mode:'box',unit_of_measurement:unit});
      if('input_number.'+h.id!==entity(k)) throw Error('Unexpected helper '+h.id);
      await api('services/input_number/set_value',{entity_id:entity(k),value});
    }
    if(!existing.some(h=>'input_number.'+h.id===override.duration)){
      const h=await call('input_number/create',{name:'Circadian override duration',min:1,max:1440,step:1,mode:'box',unit_of_measurement:'min'});
      if('input_number.'+h.id!==override.duration)throw Error('Unexpected duration helper '+h.id);
      await api('services/input_number/set_value',{entity_id:override.duration,value:15});
    }
    const texts=await call('input_text/list');
    if(!texts.some(h=>'input_text.'+h.id===override.state)){
      const h=await call('input_text/create',{name:'Circadian time override',min:0,max:255,mode:'text'});
      if('input_text.'+h.id!==override.state)throw Error('Unexpected override helper '+h.id);
      await api('services/input_text/set_value',{entity_id:override.state,value:'{}'});
    }
    const dates=await call('input_datetime/list');
    for(const [entity_id,name,date] of [[override.expiry,'Circadian override expires',true],[override.target,'Circadian target time',false]]){
      if(dates.some(h=>'input_datetime.'+h.id===entity_id))continue;
      const h=await call('input_datetime/create',{name,has_date:date,has_time:true});
      if('input_datetime.'+h.id!==entity_id)throw Error('Unexpected time helper '+h.id);
      if(!date)await api('services/input_datetime/set_datetime',{entity_id,time:'17:00:00'});
    }
    for(const [script,config] of Object.entries(lighting.scripts))await api('config/script/config/'+script,config);
    for(const a of lighting.automations)await api('config/automation/config/'+a.id,a);
    for(const k of keys)console.log(k,(await api('states/'+entity(k))).state);
    const configPath='config/automation/config/'+id;
    await api(configPath,automation);
    await api('config/automation/config/'+morningAutomation.id,morningAutomation);
    // The editor endpoint schedules an asynchronous reload of this automation.
    await new Promise(resolve=>setTimeout(resolve,1500));
    await api('services/automation/trigger',{entity_id:'automation.'+id,skip_condition:false});
    const titles=sections.map(s=>s.cards[0].title);
    const previewTypes=['custom:daily-target-card','custom:circadian-light-card'];
    // Match contents, not editable title: HA's editor may remove a stack's title.
    const ownedStack=c=>c.type==='vertical-stack' && c.cards?.length &&
      c.cards.every(card=>previewTypes.includes(card.type));
    const allCards=cards=>(cards||[]).flatMap(c=>[c,...allCards(c.cards)]);
    const currentCards=allCards(view.sections.flatMap(s=>s.cards||[]));
    const previousStack=currentCards.filter(ownedStack).at(-1);
    const temperature=[...new Map(currentCards.filter(c=>c.type==='custom:daily-target-card')
      .map(c=>[c.entity||'climate.shared_ac',c])).values()];
    const thermal=view.sections
      .filter(s=>!s.cards?.some(c=>titles.includes(c.title)&&c.entities?.some(e=>e.entity?.startsWith('input_number.circadian_'))))
      .map(s=>({...s,cards:s.cards?.filter(c=>c.type!=='custom:daily-target-card'&&!ownedStack(c))}))
      .filter(s=>s.cards?.length);
    const rhythms={type:'grid',column_span:2,cards:[{...(previousStack||{type:'vertical-stack',title:'Daily rhythms'}),
      grid_options:{columns:'full',rows:'auto'},cards:[
        ...temperature,
        ...['overheads','lamps'].map(profile=>({type:'custom:circadian-light-card',profile,title:profile==='lamps'?'Lamps':'Overheads'}))
      ]}]};
    view.sections=[rhythms,...sections,...thermal];
    view.title='Circadian Rhythm';
    for(const [i,label] of [[0,'Climate controls'],[1,'Room temperatures']]){
      const heading=thermal[i]?.cards?.[0];
      if(heading?.heading==='New section')heading.heading=label;
    }
    await call('lovelace/config/save',{url_path:dashboard,config});
    await call('lovelace/dashboards/update',{dashboard_id:dash.id,title:'Circadian Rhythm',icon:'mdi:theme-light-dark'});
    console.log('Saved',view.sections.length,'sections');
  } finally {socket.close()}
}
if(require.main===module)main().catch(e=>{console.error(e.message);process.exitCode=1});
module.exports={automation,morningAutomation,lighting,payload,valid,phase,rampWindow};
