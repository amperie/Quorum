from tests.test_ui_time_display import page as page
from tests.test_ui_time_display import renderer_bundle as renderer_bundle


def test_old_run_conflict_does_not_invalidate_current_view(page):
    result = page.evaluate('''async () => {
      const q=window.quorum;
      window.fetch=()=>new Promise(resolve=>window.finishOld=resolve);
      const old=q.api('/runs/old').catch(q.failure);
      q.state.detailEpoch++;q.state.active='new';q.state.view={run_ids:['new']};
      window.finishOld({ok:false,status:409,json:async()=>({error:{message:'Old view expired'}})});
      await old;
      return {view:q.state.view,notice:document.getElementById('notice').textContent};
    }''')
    assert result == {'view': {'run_ids': ['new']}, 'notice': ''}


def test_shared_reads_do_not_share_mutable_chart_results(page):
    result = page.evaluate('''async () => {
      const q=window.quorum;let calls=0;
      window.fetch=async()=>{calls++;return {ok:true,json:async()=>({data:{points:[{value:100}]}})};};
      const [first,second]=await Promise.all([q.api('/metric-series'),q.api('/metric-series')]);
      first.data.points[0].value=1;
      return {calls,value:second.data.points[0].value};
    }''')
    assert result == {'calls': 1, 'value': 100}


def test_new_selection_does_not_reuse_old_pending_read(page):
    result = page.evaluate('''async () => {
      const q=window.quorum;let calls=0;const pending=[];
      window.fetch=()=>{calls++;return new Promise(resolve=>pending.push(resolve));};
      const first=q.api('/runs/same');q.state.detailEpoch++;
      const second=q.api('/runs/same');
      pending.forEach(resolve=>resolve({ok:true,json:async()=>({data:{}})}));
      await Promise.all([first,second]);return calls;
    }''')
    assert result == 2


def test_oversized_response_identifies_endpoint_without_query_data(page):
    result = page.evaluate('''async () => {
      window.fetch=async()=>({ok:false,status:413,json:async()=>({error:{message:'Response exceeds byte budget; narrow the query'}})});
      try { await window.quorum.api('/runs/12345678-1234-1234-1234-123456789abc/metrics?view=private'); }
      catch(error) { return error.message; }
    }''')
    assert result == 'Response exceeds byte budget; narrow the query (GET /runs/:id/metrics)'
