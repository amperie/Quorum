import type { RecordData } from './types';
import { spaceDescriptionLines } from './space-description.js';

export function SpaceDescription({space}: {space:RecordData}) {
  return <div className="space-description"><strong>Space: {space.space_id||space.name}</strong>
    {spaceDescriptionLines(space).map((line:string,i:number)=><p key={i}>{line}</p>)}
  </div>;
}
