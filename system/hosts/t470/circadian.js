// Apply from the fleet repo: ssh T470 'sudo podman exec -i zone-configurator node -' < system/hosts/t470/circadian.js
// Requires the existing Climate dashboard, shared time helpers, MQTT and Adaptive Lighting profiles.
// Defaults seed newly created helpers only. Home Assistant owns subsequent edits.
const WebSocket = require('ws');
const {once} = require('events');
const token = process.env.HA_LONG_LIVED_TOKEN;
const url = '127.0.0.1:8123/api/';
const dashboard = 'dashboard-climate';
const id = 'shared_wake_time_adaptive_lighting';
const wake = 'input_datetime.wake_time', bed = 'input_datetime.sleep_time';
const profiles = ['switch.adaptive_lighting_day_night_cycle','switch.adaptive_lighting_lamps'];
// label, unit, minimum, maximum, step, initial value
const controls = {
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
const entity = key => 'input_number.circadian_'+key;
const num = key => `(states('${entity(key)}') | int)`;
const val = key => `{{ ${num(key)} }}`;
const sunrise = `states('${wake}')`;
const sunset = `(today_at(states('${bed}')) - timedelta(minutes=${num('sunset_lead')})).strftime('%H:%M:%S')`;
const valid = `{% set w = state_attr('${wake}', 'timestamp') %}
{% set b = state_attr('${bed}', 'timestamp') %}
{% if w is number and b is number and ${keys.map(k=>`is_number(states('${entity(k)}'))`).join(' and ')} %}
{% set span = (b-w)%86400 - 60*${num('sunset_lead')} %}
{{ span > 120 * [${num('transition')},${num('golden')}] | max
   and 86400-span > 60*(${num('dawn')}+${num('dusk')})
   and 86400-span > 120*${num('transition')}
   and ${num('white_day')} >= ${num('white_night')}
   and ${num('ceiling_day')} >= ${num('ceiling_night')} }}
{% else %}false{% endif %}`;
const payload = `{{ dict(rise=${sunrise}, sunset=${sunset}, ${['transition','golden','dawn','dusk','day_gain','night_gain','day_kelvin','night_kelvin'].map(k=>`${k}=${num(k)}`).join(', ')}) | to_json }}`;
const automation = {
  id, alias:'Shared Wake Time - Adaptive Lighting', mode:'restart',
  description:'Apply the Circadian Rhythm dashboard to lighting and publish the virtual day to screens.',
  triggers:[{trigger:'state',entity_id:[wake,bed,...keys.map(entity)]}, {trigger:'homeassistant',event:'start'},
    ...[{from:'unavailable'},{from:'unknown'},{to:'on'}].map(t=>({trigger:'state',entity_id:profiles,...t}))],
  conditions:[{condition:'template',value_template:valid}],
  actions:[...profiles.map((profile,i)=>({action:'adaptive_lighting.change_switch_settings',data:{
    entity_id:profile,use_defaults:'current',include_config_in_attributes:true,
    sunrise_time:`{{ ${sunrise} }}`,max_sunrise_time:`{{ ${sunrise} }}`,sunrise_offset:0,
    sunset_time:`{{ ${sunset} }}`,min_sunset_time:`{{ ${sunset} }}`,sunset_offset:0,
    brightness_mode:'linear',brightness_mode_time_light:`{{ 60 * ${num('transition')} }}`,brightness_mode_time_dark:0,
    min_color_temp:val('white_night'),max_color_temp:val('white_day'),
    min_brightness:val(i?'lamp_level':'ceiling_night'),max_brightness:val(i?'lamp_level':'ceiling_day')
  }})),{action:'mqtt.publish',data:{topic:'home/circadian/day',payload,retain:true,qos:1}}]
};

const group = (title,icon,rows) => ({type:'entities',title,icon,show_header_toggle:false,
  entities:rows.map(k=>controls[k]?{entity:entity(k),name:controls[k][0]}:k)});
const applied = profiles.map((p,i)=>`{% set c = state_attr('${p}', 'configuration') or {} %}
**${i?'Lamps':'Overheads'}** · {{ states('${p}') }} · {{ c.get('sunrise_time','—') }} → {{ c.get('sunset_time','—') }}`).join('\n\n');
const sections = [
  [group('Daily schedule','mdi:weather-sunset',[wake,bed,'sunset_lead','transition']),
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
    const existing=await call('input_number/list');
    for(const k of keys){
      if(existing.some(h=>'input_number.'+h.id===entity(k))) continue;
      const [,unit,min,max,step,value]=controls[k];
      const h=await call('input_number/create',{name:'Circadian '+k.replaceAll('_',' '),min,max,step,mode:'box',unit_of_measurement:unit});
      if('input_number.'+h.id!==entity(k)) throw Error('Unexpected helper '+h.id);
      await api('services/input_number/set_value',{entity_id:entity(k),value});
    }
    for(const k of keys)console.log(k,(await api('states/'+entity(k))).state);
    const configPath='config/automation/config/'+id;
    await api(configPath,automation);
    // The editor endpoint schedules an asynchronous reload of this automation.
    await new Promise(resolve=>setTimeout(resolve,1500));
    await api('services/automation/trigger',{entity_id:'automation.'+id,skip_condition:false});
    const titles=sections.map(s=>s.cards[0].title);
    const thermal=view.sections.filter(s=>!s.cards?.some(c=>titles.includes(c.title)&&c.entities?.some(e=>e.entity?.startsWith('input_number.circadian_'))));
    view.sections=[...sections,...thermal];
    view.title='Circadian Rhythm';
    for(const [i,label] of [[1,'Climate controls'],[2,'Room temperatures']]){
      const heading=thermal[i]?.cards?.[0];
      if(heading?.heading==='New section')heading.heading=label;
    }
    await call('lovelace/config/save',{url_path:dashboard,config});
    await call('lovelace/dashboards/update',{dashboard_id:dash.id,title:'Circadian Rhythm',icon:'mdi:theme-light-dark'});
    console.log('Saved',view.sections.length,'sections');
  } finally {socket.close()}
}
main().catch(e=>{console.error(e.message);process.exitCode=1});
