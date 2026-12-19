// Shared state is atomic JSON. A separate date/time helper schedules precise expiry.
const state = 'input_text.circadian_time_override';
const expiry = 'input_datetime.circadian_override_expires';
const target = 'input_datetime.circadian_target_time';
const duration = 'input_number.circadian_override_duration';
const raw = `(states('${state}') | from_json({}))`;
const active = `${raw}.get('expires', 0) | float(0) > as_timestamp(now())`;
const offset = `(${raw}.get('offset', 0) | float(0) if ${active} else 0)`;
const shift = expression => `(today_at(${expression}) - timedelta(seconds=${offset})).strftime('%H:%M:%S')`;

// Assist's free-form slots include both digit and spoken-number transcripts.
const words = {zero:0,oh:0,one:1,two:2,three:3,four:4,five:5,six:6,seven:7,eight:8,nine:9,ten:10,
  eleven:11,twelve:12,thirteen:13,fourteen:14,fifteen:15,sixteen:16,seventeen:17,eighteen:18,nineteen:19,
  twenty:20,thirty:30,forty:40,fifty:50,sixty:60,seventy:70,eighty:80,ninety:90};
const numberMacro = `{% macro number(text) -%}
{% set words = ${JSON.stringify(words)} %}
{% set text = text | trim %}{% set n = namespace(value=0, valid=true) %}
{% if is_number(text) %}{{ text | float }}{% else %}
{% for w in text.replace('-', ' ').split() %}
{% if w in words %}{% set n.value = n.value + words[w] %}{% else %}{% set n.valid = false %}{% endif %}
{% endfor %}{{ n.value if n.valid and text else -1 }}{% endif %}{%- endmacro %}`;
const timeTemplate = `${numberMacro}
{% set t = trigger.slots.time | lower | replace('.', '') | trim %}
{% set t = t | regex_replace('\\\\s+', ' ') %}
{% if t in ['noon', 'midday', '12 noon'] %}12:00:00
{% elif t in ['midnight', '12 midnight'] %}00:00:00
{% else %}
{% set suffix = 'am' if t.endswith('am') or t.endswith('a m') else 'pm' if t.endswith('pm') or t.endswith('p m') else '' %}
{% set t = t | regex_replace('\\\\s*[ap]\\\\s*m$', '') | replace("o'clock", '') | trim %}
{% set parts = t.split(':') if ':' in t else t.split(' ') %}
{% set h = number(parts[0]) | float(-1) %}
{% set m = number(parts[1:] | join(' ')) | float(-1) if parts | count > 1 else 0 %}
{% if h == h | int and m == m | int and 0 <= m < 60 and ((suffix and 1 <= h <= 12) or (not suffix and 0 <= h < 24)) %}
{{ '%02d:%02d:00' | format((h | int % 12 + (12 if suffix == 'pm' else 0)) if suffix else h | int, m | int) }}
{% else %}invalid{% endif %}{% endif %}`;
const durationTemplate = `${numberMacro}
{% set text = trigger.slots.duration | default('') | lower | trim %}
{% if not text %}{{ states('${duration}') | float(15) }}{% else %}
{% set text = text | replace('a quarter of an hour', '15 minutes') | replace('half an hour', '30 minutes') | replace('an hour', '1 hour') | replace('a minute', '1 minute') %}
{% set parts = text | regex_findall('(.+?)\\\\s+(hours?|minutes?)(?:\\\\s+and\\\\s+|\\\\s+|$)') %}
{% set n = namespace(total=0, valid=true, consumed='') %}
{% for quantity, unit in parts %}{% set q = number(quantity) | float(-1) %}
{% if q <= 0 %}{% set n.valid = false %}{% endif %}
{% set n.total = n.total + q * (60 if unit.startswith('hour') else 1) %}
{% set n.consumed = n.consumed + quantity + unit %}{% endfor %}
{% set compact = text | regex_replace('\\\\s+and\\\\s+|\\\\s+', '') %}
{{ n.total if n.valid and parts and n.consumed | replace(' ', '') == compact else -1 }}{% endif %}`;

function build(profiles) {
  const service = (action,data={}) => ({action,data});
  const apply = service('automation.trigger',{entity_id:'automation.shared_wake_time_adaptive_lighting',skip_condition:false});
  const reset = profiles.flatMap(entity_id=>[
    service('adaptive_lighting.set_manual_control',{entity_id,manual_control:false}),
    service('adaptive_lighting.apply',{entity_id,turn_on_lights:false,adapt_brightness:true,adapt_color:true,transition:1})
  ]);
  const enable = [service('switch.turn_off',{entity_id:profiles.map(p=>p.replace('adaptive_lighting_', 'adaptive_lighting_sleep_mode_'))}),
    service('switch.turn_on',{entity_id:profiles.flatMap(p=>[p,p.replace('adaptive_lighting_', 'adaptive_lighting_adapt_color_'),p.replace('adaptive_lighting_', 'adaptive_lighting_adapt_brightness_')])})];
  const refresh = [apply,...enable,...reset];
  const scripts = {
    circadian_set_time:{alias:'Set time',icon:'mdi:clock-edit-outline',mode:'queued',max:5,
      description:'Override lighting and displays only. Virtual time advances; default duration is 15 minutes.',
      fields:{time:{description:'Virtual time (24-hour HH:MM or HH:MM:SS). Omit to use dashboard time.',selector:{time:{}}},
        duration_minutes:{description:'Optional duration in minutes. Default: dashboard duration (initially 15).',selector:{number:{min:1,max:1440,mode:'box'}}}},
      sequence:[{variables:{restoring:'{{ restore_normal | default(false) | bool }}'}},
        {if:`{{ expired_only | default(false) | bool and not (${raw}.get('expires', 0) | float(0) > 0 and not (${active})) }}`,
          then:[{stop:'No expired override remains.'}]},
        {if:'{{ restoring }}',then:[service('input_text.set_value',{entity_id:state,value:'{}'})],else:[
        {variables:{requested_time:`{{ time | default(states('${target}'), true) }}`,minutes:`{{ duration_minutes | default(states('${duration}')) | float(0) }}`}},
        {if:`{{ not (requested_time | regex_match('^([01]?[0-9]|2[0-3]):[0-5][0-9](:[0-5][0-9])?$')) or not (1 <= minutes <= 1440) }}`,
          then:[{stop:'Provide a valid time and a duration between 1 minute and 24 hours.',error:true}]},
        {variables:{ends:'{{ as_timestamp(now()) | int + (minutes * 60) | int }}',
          seconds:'{{ as_timestamp(today_at(requested_time)) - as_timestamp(now()) }}'}},
        service('input_datetime.set_datetime',{entity_id:expiry,timestamp:'{{ ends }}'}),
        service('input_text.set_value',{entity_id:state,value:'{{ dict(offset=seconds | round(0) | int, expires=ends | int) | to_json }}'})]},
        ...refresh]},
    circadian_restore_lighting:{alias:'Restore lighting',icon:'mdi:theme-light-dark',mode:'queued',max:5,
      description:'Cancel virtual time and manual light colors/brightness; restore current real-time lighting and screens.',
      sequence:[service('script.circadian_set_time',{restore_normal:true})]}
  };
  const automations = [
    {id:'circadian_override_expiry',alias:'Circadian override expiry',mode:'single',
      triggers:[{trigger:'time',at:expiry},{trigger:'homeassistant',event:'start'},
        {trigger:'time_pattern',minutes:'/1'}],
      conditions:[{condition:'template',value_template:`{{ ${raw}.get('expires', 0) | float(0) > 0 and not (${active}) }}`}],
      actions:[service('script.circadian_set_time',{restore_normal:true,expired_only:true})]},
    {id:'circadian_restore_voice',alias:'Restore lighting voice command',mode:'single',
      triggers:[{trigger:'conversation',command:['restore lighting','[please] restore [the] lighting','reset lighting']}],
      actions:[service('script.circadian_restore_lighting'),{set_conversation_response:'Lighting and screens restored to the current time.'}]},
    {id:'circadian_set_time_voice',alias:'Set time voice command',mode:'queued',max:5,
      triggers:[{trigger:'conversation',command:['(set time|time set) [to] {time} for {duration}','(set time|time set) [to] {time}']}],
      actions:[{variables:{parsed_time:timeTemplate,parsed_duration:durationTemplate}},
        {if:"{{ parsed_time == 'invalid' or not (1 <= parsed_duration | float(-1) <= 1440) }}",
          then:[{set_conversation_response:'Please give a time such as 5 PM and a duration between one minute and 24 hours.'}],
          else:[service('script.circadian_set_time',{time:'{{ parsed_time }}',duration_minutes:'{{ parsed_duration }}'}),
            {set_conversation_response:"Lighting set to {{ parsed_time[:5] }} for {{ parsed_duration | float | round(1) }} minutes."}]}]}
  ];
  const cards = [{type:'entities',title:'Lighting time override',show_header_toggle:false,entities:[
    {entity:target,name:'Behave like this time'}, {entity:duration,name:'Override duration'}]},
    {type:'horizontal-stack',cards:[['Set time','mdi:clock-edit-outline','circadian_set_time'],
      ['Restore lighting','mdi:theme-light-dark','circadian_restore_lighting']].map(([name,icon,script])=>({
        type:'button',name,icon,tap_action:{action:'perform-action',perform_action:'script.'+script,data:{}},
        hold_action:{action:'none'},double_tap_action:{action:'none'}
      }))},
    {type:'markdown',content:`{% set o = ${raw} %}{% if ${active} %}**Time override active** · Lighting time: {{ (now() + timedelta(seconds=o.get('offset',0))).strftime('%-I:%M %p') }} · {{ ((o.get('expires',0) - as_timestamp(now())) / 60) | round(0,'ceil') | int }} min remaining.\n\nEnds {{ o.get('expires',0) | timestamp_custom('%-I:%M %p') }}. Temperature and computer lockout still use real time.{% else %}**Normal lighting** · Following current real time.{% endif %}`}];
  return {scripts,automations,cards};
}
module.exports={build,state,expiry,target,duration,raw,active,offset,shift,timeTemplate,durationTemplate};
