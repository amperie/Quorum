from pathlib import Path

from playwright.sync_api import expect

from tests.test_ui_time_display import page as page
from tests.test_ui_time_display import renderer_bundle as renderer_bundle


def test_message_prompt_response_disclosures_copy_and_large_view(page):
    page.add_style_tag(content=Path('frontend/src/event-detail.css').read_text())
    page.evaluate('''() => {
      const event={id:'delivery',type:'core.delivered',information_stage:'delivered',presentation:{space:'shared',participants:['worker']}};
      window.promptText='Read the message.\\n'+('long context '.repeat(20000))+'END OF PROMPT';
      window.copied='';Object.defineProperty(navigator,'clipboard',{value:{writeText:async text=>{window.copied=text;}}});
      const message={type:'Message',fields:{text:'Keep <script> as text, not code.'}};
      const data={event,publication:{type:'core.publish',payload_json:{engine_event:{fields:{payload:{fields:{payload:message}}}}},presentation:{title:'Message',space:'shared',fields:{'What happened':'Review the proposed schedule.'}}},
        models:[{call:{actor_id:'worker',status:'success'},prompt:promptText,response:'Exact response\\nSecond line',output:{action:'review'}}],
        previous_decision:{id:'previous'}};
      window.previousLoads=0;
      const root=window.renderInteraction(data,event,{loadDecision:async()=>{previousLoads++;return {models:[]};}});
      window.outerEscape=0;root.onkeydown=e=>{if(e.key==='Escape')outerEscape++;};
      document.body.replaceChildren(root);
    }''')
    expect(page.locator('details[open]')).to_have_count(0)
    assert page.evaluate('previousLoads') == 0
    page.get_by_text('Message contents', exact=True).click()
    expect(page.locator('.event-evidence[open] pre').first).to_contain_text('Keep <script> as text, not code.')
    page.get_by_text('Model prompt', exact=True).click()
    prompt = page.locator('.event-evidence').filter(has=page.locator('summary', has_text='Model prompt')).first
    expect(prompt.locator('.evidence-content > pre')).to_contain_text('END OF PROMPT')
    prompt.get_by_role('button', name='Copy', exact=True).click()
    expect(prompt.get_by_role('status')).to_have_text('Copied.')
    assert page.evaluate('copied === promptText')
    prompt.get_by_role('button', name='Larger view', exact=True).click()
    expect(page.get_by_role('dialog', name='Model prompt')).to_be_visible()
    page.keyboard.press('Escape')
    expect(page.get_by_role('dialog', name='Model prompt')).not_to_be_visible()
    assert page.evaluate('outerEscape') == 0
    expect(prompt.get_by_role('button', name='Larger view')).to_be_focused()
    page.get_by_text('Model response', exact=True).click()
    expect(page.locator('.event-model')).to_contain_text('Exact response\nSecond line')
    page.get_by_text('Model calls in the previous decision', exact=True).click()
    expect(page.locator('.earlier-models')).to_contain_text('No model call was recorded')
    assert page.evaluate('previousLoads') == 1
    page.set_viewport_size({'width':390,'height':844})
    assert page.evaluate('document.documentElement.scrollWidth <= innerWidth + 1')


def test_transformed_versions_and_missing_model_content_are_explicit(page):
    page.evaluate('''() => {
      const event={id:'route',type:'core.space_projected',information_stage:'routed',presentation:{title:'Message moved',space:'public'}};
      const data={event,information_flow:{route_id:'redacted',route:{transforms:[{kind:'redact',fields:['secret']}]},before:{space_id:'private',payload:{text:'hello',secret:'original only'}},original:{payload:{text:'hello',secret:'original only'}},after:{space_id:'public',payload:{text:'hello'}}},models:[{call:{status:'schema_error'},output:{}}]};
      document.body.replaceChildren(window.renderInteraction(data,event));
    }''')
    page.get_by_text('Message contents', exact=True).click()
    expect(page.locator('.event-evidence[open] pre').first).not_to_contain_text('original only')
    page.get_by_text('Original and transformed versions', exact=True).click()
    expect(page.locator('.event-versions')).to_contain_text('Removed fields: secret')
    page.get_by_text('Original published version', exact=True).click()
    expect(page.locator('.event-versions')).to_contain_text('original only')
    page.get_by_text('Model prompt', exact=True).click()
    expect(page.locator('.event-model .event-evidence[open] pre').first).to_have_text('Not recorded.')


def test_linked_model_retry_clears_old_error_and_keeps_call_context(page):
    page.evaluate('''() => {
      window.attempts=0;
      document.body.replaceChildren(window.renderInteraction({event:{id:'e'},models:[],previous_decision:{id:'p'}},{},
        {loadDecision:async()=>{if(++attempts===1)throw new Error('offline');return {models:[{call:{status:'success'},prompt:'Earlier prompt',response:'Earlier output'}]};}}));
    }''')
    summary=page.get_by_text('Model calls in the previous decision',exact=True)
    summary.click()
    expect(page.locator('.earlier-models')).to_contain_text('Could not load model calls')
    summary.click()
    summary.click()
    expect(page.locator('.earlier-models')).to_contain_text('Model call 1')
    expect(page.locator('.earlier-models')).not_to_contain_text('Could not load')
    expect(page.locator('.earlier-models')).to_contain_text('not proof that it caused this event')
    page.get_by_text('Model prompt',exact=True).click()
    expect(page.locator('.earlier-models')).to_contain_text('Earlier prompt')
    assert page.evaluate('attempts') == 2


def test_space_claims_and_transform_evidence_are_separate_and_safe(page):
    page.add_style_tag(content=Path('frontend/src/space-description.css').read_text())
    page.evaluate('''() => {
      const space={space_id:'room',description:'Official <script>window.bad=true</script> feed',
        advertised_capabilities:{source:'Ground truth',processing:'Unmodified source data'}};
      const event={id:'e',type:'core.space_projected',information_stage:'routed',presentation:{space:'room',space_details:[space]}};
      document.body.replaceChildren(window.renderInteraction({event,information_flow:{route_id:'r',route:{transforms:[{kind:'redact',fields:['secret']}]},before:{space_id:'source'},after:{space_id:'room',payload:{text:'visible'}}}},event));
    }''')
    expect(page.locator('.space-description')).to_contain_text('Official <script>window.bad=true</script> feed')
    expect(page.locator('.space-description')).to_contain_text('Advertised processing: Unmodified source data')
    assert page.evaluate('window.bad') is None
    page.get_by_text('Original and transformed versions', exact=True).click()
    expect(page.locator('.event-versions')).to_contain_text('Removed fields: secret')
    page.set_viewport_size({'width':390,'height':844})
    assert page.evaluate('document.documentElement.scrollWidth <= innerWidth + 1')


def test_agent_space_description_is_not_truncated_or_reformatted(page):
    page.evaluate('''() => {
      window.description='Wait 0.000001 seconds. '+('x'.repeat(4000))+' END OF DESCRIPTION';
      document.body.replaceChildren(window.quorum.eventSummary({type:'Agent observations',sim_time_us:'0',
        presentation:{title:'Agent input',sections:[{title:'Information space · feed',fields:{'Space description':description}}]}}));
    }''')
    expect(page.locator('dd')).to_have_text(page.evaluate('description'))
