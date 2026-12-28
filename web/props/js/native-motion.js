// Pure native-track evaluator. Data comes exclusively from Forge's .clip decoder.
export const COEFFICIENTS=[.9223620295524597,-2.3059051036834717,2.8912253379821777,-2.030932903289795,.5227404832839966,.0002550582867115736];
export function nativeQuaternion(a,b,t){
  const dot=a.reduce((v,x,i)=>v+x*b[i],0);
  if(dot<0)a=a.map(x=>-x);
  let h=COEFFICIENTS[0];for(let i=1;i<COEFFICIENTS.length;i++)h=h*t+COEFFICIENTS[i];
  t+=(1-Math.abs(dot))*h;
  const q=a.map((x,i)=>x+(b[i]-x)*t),n=Math.hypot(...q);
  if(!n)throw Error('Invalid native quaternion');return q.map(x=>x/n);
}
export function nativeTrack(track,frame,rotation=false){
  if(!track.width)return track.base;
  const whole=Math.floor(frame),fraction=frame-whole;
  let lo=0,hi=track.runs.length;
  while(lo<hi){const mid=(lo+hi)>>1;if(track.runs[mid].first<=whole)lo=mid+1;else hi=mid;}
  const run=track.runs[lo-1];if(!run)throw Error('Missing native segment');
  let local=whole-run.first,sample=run.sample,t;
  if(run.constant)t=local+1>=run.length?fraction:0;
  else if(!track.sparse){sample+=local;t=fraction;}
  else{
    const span=track.stride+3,block=Math.floor(local/span);local%=span;
    const remaining=Math.min(run.length-block*span,span),[a,storedB]=run.timing[block],b=Math.min(storedB,remaining);
    sample+=block*3;
    if(local<a)t=(local+fraction)/a;
    else if(local<b){sample++;t=(local-a+fraction)/(b-a);}
    else{sample+=2;t=(local-b+fraction)/(remaining-b);}
  }
  const a=track.samples[sample];if(!a)throw Error('Missing native key');
  if(t===0)return a;
  const b=track.samples[sample+1];if(!b)throw Error('Missing native interpolation key');
  return rotation?nativeQuaternion(a,b,t):a.map((x,i)=>x+(b[i]-x)*t);
}
export function nativeFrame(motion,frame){
  if(!Number.isFinite(frame))throw Error('Invalid native time');
  frame=Math.min(Math.max(frame,0),motion.frame_count-1);
  if(motion.disabled_interpolation_frames.includes(Math.floor(frame)+1))frame=Math.floor(frame);
  return motion.tracks.map(t=>({bone_index:t.bone_index,hash:t.hash,
    translation:nativeTrack(t.translation,frame),rotation:nativeTrack(t.rotation,frame,true)}));
}
