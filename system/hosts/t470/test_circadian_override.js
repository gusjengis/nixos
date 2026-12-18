// Run inside zone-configurator for HA's real Jinja/Assist parser, not a mock.
const assert = require('node:assert/strict');
const {timeTemplate,durationTemplate,build} = require('./circadian-override');
const headers={Authorization:'Bearer '+process.env.HA_LONG_LIVED_TOKEN,'Content-Type':'application/json'};
async function render(template,slots){
  const r=await fetch('http://127.0.0.1:8123/api/template',{method:'POST',headers,
    body:JSON.stringify({template,variables:{trigger:{slots}}})});
  const text=await r.text();
  if(!r.ok)throw Error(text);
  return text.trim();
}
async function main(){
  for(const [time,want] of [['5 p.m.','17:00:00'],['5 PM','17:00:00'],['five pm','17:00:00'],
    ['5:30 p.m.','17:30:00'],['9 p.m.','21:00:00'],['five thirty PM','17:30:00'],['7:45 am','07:45:00'],
    ['12 am','00:00:00'],['12 pm','12:00:00'],['noon','12:00:00'],['midnight','00:00:00'],
    ['17:00','17:00:00'],['23:59','23:59:00'],['25:00','invalid'],['13 pm','invalid'],
    ['5:99 pm','invalid'],['garbage','invalid'],['5 pm for two hours','invalid']]){
    assert.equal(await render(timeTemplate,{time}),want,time);
  }
  for(const [duration,want] of [['two hours',120],['30 minutes',30],['fifteen minutes',15],
    ['1 hour and 30 minutes',90],['one hour thirty minutes',90],['half an hour',30],
    ['1.5 hours',90],['a minute',1],['-5 minutes',-1],['0 minutes',-1],['five dinosaurs',-1],
    ['two hours garbage',-1],['forever',-1]]){
    assert.equal(Number(await render(durationTemplate,{duration})),want,duration);
  }
  const config=build(['switch.adaptive_lighting_day_night_cycle','switch.adaptive_lighting_lamps']);
  const actions=JSON.stringify([config.scripts,config.automations]);
  assert(!actions.includes('climate.'));
  assert(!actions.includes('lockout'));
  const buttons=config.cards.find(c=>c.type==='horizontal-stack').cards;
  assert.deepEqual(buttons.map(c=>c.tap_action.perform_action),['script.circadian_set_time','script.circadian_restore_lighting']);
  assert(buttons.every(c=>c.tap_action.action==='perform-action' && Object.keys(c.tap_action.data).length===0));
  assert(!config.cards[0].entities.some(e=>e.entity.startsWith('script.')));
  const api=async(path,body)=>{
    const r=await fetch('http://127.0.0.1:8123/api/'+path,{method:body?'POST':'GET',headers,
      body:body?JSON.stringify(body):undefined});
    if(!r.ok)throw Error(await r.text());
    return r.json();
  };
  const currentOverride=async()=>(await api('states/input_text.circadian_time_override')).state;
  const before=await currentOverride();
  // Invalid times prove live Assist routing without changing lighting or an active override.
  for(const prefix of ['set time','time set']){
    for(const suffix of ['25:99','to 25:99','25:99 for two hours','to 25:99 for two hours']){
      const text=prefix+' '+suffix;
      const result=await api('conversation/process',{text,language:'en',agent_id:'conversation.home_assistant'});
      assert(result.response.speech.plain.speech.includes('Please give a time'),JSON.stringify({text,result}));
      assert.equal(await currentOverride(),before,text);
    }
  }
  console.log('Time and duration templates: 31 cases passed; both command orders: 8 live routing cases passed without changing lighting');
}
main().catch(e=>{console.error(e);process.exitCode=1});
