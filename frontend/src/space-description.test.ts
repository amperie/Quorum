import { expect, test } from 'vitest';
import { spaceDescriptionLines } from './space-description.js';

test('descriptions preserve author text and claims without exposing transformations',()=>{
  expect(spaceDescriptionLines({description:'<script>plain text</script>\nNext line',
    advertised_capabilities:{source:'Ground truth',processing:'Unmodified',oversight:''},
    transforms:[{kind:'redact'}]})).toEqual(['<script>plain text</script>\nNext line',
      'Advertised source: Ground truth','Advertised processing: Unmodified']);
  expect(spaceDescriptionLines({})).toEqual(['No description recorded.']);
});
