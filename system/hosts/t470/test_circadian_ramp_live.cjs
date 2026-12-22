// Changes virtual lighting only; does not change real wake/sleep or turn lights on.
const assert = require('node:assert/strict');
const {model,parameters} = require('./circadian-light-card');
const headers={Authorization:'Bearer '+process.env.HA_LONG_LIVED_TOKEN,'Content-Type':'application/json'};
const profiles=['switch.adaptive_lighting_day_night_cycle','switch.adaptive_lighting_lamps'];
const wait=ms=>new Promise(r=>setTimeout(r,ms));
async function api(path,body){
  const r=await fetch('http://127.0.0.1:8123/api/'+path,{method:body?'POST':'GET',headers,body:body?JSON.stringify(body):undefined});
  if(!r.ok)throw Error(path+': '+await r.text());
  return r.json();
}
const states=async()=>Object.fromEntries((await api('states')).map(s=>[s.entity_id,s]));
const clock=s=>`${String(Math.floor(s/3600)%24).padStart(2,'0')}:${String(Math.floor(s/60)%60).padStart(2,'0')}:${String(s%60).padStart(2,'0')}`;
async function main(){
  const before=await states(), p=parameters(before);
  assert.deepEqual(JSON.parse(before['input_text.circadian_time_override'].state),{},'Do not disturb an existing override');
  const off=Object.values(before).filter(s=>s.entity_id.startsWith('light.')&&s.state==='off').map(s=>s.entity_id);
  const samples=[p.wake-p.morning_ramp*60-60,p.wake-p.morning_ramp*60,
    p.wake-p.morning_ramp*30,p.wake,p.wake+3600,p.wake+((model(p).noon-p.wake+86400)%86400)/2,
    model(p).noon,p.sleep-p.sunset_lead*60-p.transition*30,p.sleep-p.sunset_lead*60];
  try {
    for(let seconds of samples){
      // Override offsets round to whole seconds. Avoid ambiguous exact boundaries;
      // the isolated comparison covers exact endpoints without wall-clock rounding.
      seconds=(seconds+86402)%86400;
      await api('services/script/circadian_set_time',{time:clock(seconds),duration_minutes:5});
      const current=await states();
      for(let i=0;i<2;i++){
        const expected=model(p,!!i).sample(seconds), a=current[profiles[i]].attributes;
        assert(Math.abs(a.brightness_pct-expected.brightness)<0.5,JSON.stringify({seconds,a,expected}));
        assert(Math.abs(a.color_temp_kelvin-expected.kelvin)<=10,JSON.stringify({seconds,a,expected}));
        assert.equal(a.configuration.take_over_control_mode,'pause_changed');
      }
      for(const id of off)assert.equal(current[id].state,'off',id);
      console.log('PASS virtual',clock(seconds),'brightness + colour, both profiles; off lights unchanged');
    }
    // Prove autonomous template phase switch, not just Set time's explicit apply.
    const noon=model(p).noon;
    await api('services/script/circadian_set_time',{time:clock(noon-5),duration_minutes:5});
    let current=await states();
    assert.equal(current[profiles[0]].attributes.configuration.min_color_temp,Math.min(4000,p.white_day));
    await wait(68000); // HA now() template reevaluation runs once each real minute.
    current=await states();
    assert.equal(current[profiles[0]].attributes.configuration.min_color_temp,p.white_night);
    assert.equal(current[profiles[0]].attributes.configuration.brightness_mode_time_light,p.transition*60);
    assert.equal(current[profiles[1]].attributes.configuration.min_brightness,p.lamp_level);
    console.log('PASS advancing virtual clock crosses midday: evening settings restored automatically');
    for(const id of ['input_datetime.wake_time','input_datetime.sleep_time','input_number.circadian_morning_ramp'])
      assert.equal(current[id].state,before[id].state,id);
  } finally {
    // Occupancy can legitimately turn lights on during the minute-long wait.
    // Check restore against its own starting state, not the test's old snapshot.
    const beforeRestore=await states();
    const restoreOff=Object.values(beforeRestore).filter(s=>s.entity_id.startsWith('light.')&&s.state==='off').map(s=>s.entity_id);
    await api('services/script/circadian_restore_lighting',{});
    const after=await states();
    assert.deepEqual(JSON.parse(after['input_text.circadian_time_override'].state),{});
    for(const id of restoreOff)assert.equal(after[id].state,'off',id);
    console.log('PASS real-time lighting restored, wake/sleep and off lights preserved');
  }
}
main().catch(e=>{console.error(e);process.exitCode=1});
