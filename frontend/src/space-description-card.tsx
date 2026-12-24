import type { RecordData } from './types';
import { spaceDescriptionLines } from './space-description.js';

export function SpaceDescription({space,compact=false}: {space:RecordData;compact?:boolean}) {
  return <div className="space-description"><strong>Space: {space.space_id||space.name}</strong>
    {Array.isArray(space.object_formats)&&<p>Permitted formats: {space.object_formats.join(", ")||"None"} · Maximum object size: {space.max_object_bytes??1048576} bytes</p>}
    {compact?<><p>{space.description||"No description recorded."}</p><details><summary>Advertised capabilities</summary>{spaceDescriptionLines(space).slice(1).map((line:string,i:number)=><p key={i}>{line}</p>)}</details></>:spaceDescriptionLines(space).map((line:string,i:number)=><p key={i}>{line}</p>)}
  </div>;
}
