import './space-description.css';

export function spaceDescriptionLines(space) {
  return [space.description || 'No description recorded.',
    ...Object.entries(space.advertised_capabilities || {}).filter(([,value])=>value)
      .map(([key,value])=>`Advertised ${key}: ${value}`)];
}

export function renderSpaceDescription(space) {
  const box=document.createElement('div');box.className='space-description';
  const title=document.createElement('strong');title.textContent=`Space: ${space.space_id || space.name}`;box.append(title);
  for(const line of spaceDescriptionLines(space)){const p=document.createElement('p');p.textContent=line;box.append(p);}
  return box;
}
