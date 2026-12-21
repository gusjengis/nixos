import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
const source=readFileSync(new URL('./daily-target-card.js',import.meta.url),'utf8');
const {clockLabel,chartMarkup,scheduleModel}=await import('data:text/javascript;base64,'+Buffer.from(source).toString('base64'));
for(const [seconds,expected] of [[0,'12:00 AM'],[43200,'12:00 PM'],[48600,'1:30 PM'],[86400,'12:00 AM'],[48603,'1:30:03 PM']])
  assert.equal(clockLabel(seconds),expected);
const points=[{seconds:0,temperature:68,label:'Night minimum'},
  {seconds:27000,temperature:71,label:'Wake'},{seconds:82800,temperature:68,label:'Sleep'}];
for(const width of [342,697]){
  const html=chartMarkup(points,width);
  for(const label of ['wake','sleep'])assert.equal(html.split(`data-marker="${label}"`).length-1,1);
  assert(html.includes('7:30 AM'));
  assert(html.includes('11:00 PM'));
  assert(!html.includes('23:00'));
  assert.equal(scheduleModel(points).points.length,3);
}
console.log('PASS 12-hour midnight/noon/seconds, responsive chart, wake/sleep markers');
