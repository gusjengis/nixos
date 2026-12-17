// Deliberately changes live lighting, then leaves normal lighting restored.
// Run in zone-configurator only when a short lighting test is acceptable.
const assert = require('node:assert/strict');
const headers={Authorization:'Bearer '+process.env.HA_LONG_LIVED_TOKEN,'Content-Type':'application/json'};
const profiles=['switch.adaptive_lighting_day_night_cycle','switch.adaptive_lighting_lamps'];
const wait=ms=>new Promise(r=>setTimeout(r,ms));
async function api(path,body){
  const r=await fetch('http://127.0.0.1:8123/api/'+path,{method:body?'POST':'GET',headers,body:body?JSON.stringify(body):undefined});
  if(!r.ok)throw Error(path+': '+await r.text());
  return r.json();
}
const state=id=>api('states/'+id);
const override=async()=>JSON.parse((await state('input_text.circadian_time_override')).state);
async function say(text){
  const result=await api('conversation/process',{text,language:'en',agent_id:'conversation.home_assistant'});
  assert.equal(result.response.response_type,'action_done',JSON.stringify(result));
  console.log(text,'=>',result.response.speech.plain.speech);
  return result;
}
async function main(){
  await say('restore lighting');
  const before=await api('states');
  const managed=(await Promise.all(profiles.map(state))).flatMap(s=>s.attributes.configuration.lights);
  const off=before.filter(s=>managed.includes(s.entity_id)&&s.state==='off').map(s=>s.entity_id);
  const untouched=['input_datetime.wake_time','input_datetime.sleep_time','input_number.circadian_wind_down_duration'];
  const baseline=Object.fromEntries(before.filter(s=>untouched.includes(s.entity_id)).map(s=>[s.entity_id,s.state]));
  const normalRise=(await state(profiles[0])).attributes.configuration.sunrise_time;
  try{
    const start=Date.now()/1000;
    await say('set time to 5 p.m.');
    let o=await override();
    assert(o.expires-start>=895 && o.expires-start<=905,JSON.stringify(o));
    const shifted=(await state(profiles[0])).attributes;
    assert.equal(shifted.brightness_pct,100);
    assert.notEqual(shifted.configuration.sunrise_time,normalRise);
    for(const id of off)assert.equal((await state(id)).state,'off',id);
    console.log('PASS default 15 minutes; overheads 100%; off lights unchanged');
    await say('set time to five thirty pm for two hours');
    o=await override();assert(o.expires-Date.now()/1000>7190);
    await say('restore lighting');
    assert.deepEqual(await override(),{});
    assert.equal((await state(profiles[0])).attributes.configuration.sunrise_time,normalRise);
    for(const id of profiles)assert.deepEqual((await state(id)).attributes.manual_control,[]);
    const lamp=managed.find(id=>before.find(s=>s.entity_id===id&&s.state==='on'&&s.attributes.supported_color_modes?.includes('xy')));
    assert(lamp,'An already-on color light is needed to test manual color restore');
    await api('services/light/turn_on',{entity_id:lamp,rgb_color:[255,0,0],transition:0});
    const profile=(await Promise.all(profiles.map(state))).find(s=>s.attributes.configuration.lights.includes(lamp)).entity_id;
    await api('services/adaptive_lighting/set_manual_control',{entity_id:profile,lights:[lamp],manual_control:true});
    await say('restore lighting');
    await wait(2500);
    assert(!(await state(profile)).attributes.manual_control.includes(lamp));
    const restored=await state(lamp);
    assert.equal(restored.attributes.color_mode,'color_temp',JSON.stringify(restored.attributes));
    console.log('PASS restore clears manual red color without an active time override');
    const prior=await override();
    const invalid=await api('conversation/process',{text:'set time to 25:99 for two hours',language:'en',agent_id:'conversation.home_assistant'});
    assert(invalid.response.speech.plain.speech.includes('Please give a time'));
    assert.deepEqual(await override(),prior);
    await say('set time to 5 pm for one minute');
    o=await override();
    await wait(Math.max(0,o.expires*1000-Date.now())+4000);
    assert.deepEqual(await override(),{});
    for(const id of profiles){
      const a=(await state(id)).attributes;
      assert.equal(a.configuration.sunrise_time,normalRise);
      assert.deepEqual(a.manual_control,[]);
      assert.equal(a.configuration.take_over_control_mode,'pause_changed');
      assert.equal(a.configuration.detect_non_ha_changes,true);
      assert.equal(a.configuration.autoreset_control_seconds,900);
    }
    for(const [id,value] of Object.entries(baseline))assert.equal((await state(id)).state,value,id);
    console.log('PASS actual timed expiry; real schedule restored; manual override settings and shared schedule untouched');
  }finally{
    await api('services/script/circadian_restore_lighting',{});
  }
}
main().catch(e=>{console.error(e);process.exitCode=1});
