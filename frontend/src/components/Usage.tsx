import {useState} from "react";
import {request} from "../services/api";
interface Counts {attempts:number;successes:number;quota_errors:number;audio_seconds:number;input_tokens:number|null;output_tokens:number|null;latency_seconds:number}
export function Usage(){
 const [data,setData]=useState<{services:Record<string,Counts>;fallbacks:Record<string,number>}|null>(null),[error,setError]=useState("");
 return <section className="panel media-form"><h2>Google request accounting</h2>
 <p>Requests and fallbacks recorded by this workspace. Google manages project quotas.</p>
 <button onClick={()=>request<NonNullable<typeof data>>("/study/usage").then(setData).catch(e=>setError(e.message))}>Read local counters</button>
 {error&&<p role="alert">{error}</p>}{data&&<>{!Object.keys(data.services).length&&<p>No Google requests recorded.</p>}
 {Object.entries(data.services).map(([s,v])=><p key={s}>{s} · {v.attempts} reserved requests · {v.successes} recorded successes · {v.quota_errors} quota errors · {v.audio_seconds.toFixed(1)} audio seconds · {v.input_tokens??"unreported"} input tokens · {v.output_tokens??"unreported"} output tokens · {v.latency_seconds.toFixed(1)} s measured request time</p>)}
 <p>Fallback records · {Object.entries(data.fallbacks).map(([s,n])=>s+" "+n).join(" · ")}</p></>}</section>
}
