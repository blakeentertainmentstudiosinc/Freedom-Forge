'use strict';
// Blender -> MCD converter workshop. The heavy lifting lives in
// engine/mcd_converter.py: this file only collects paths and reports results.
async function showMcdConverter(){
  const status=await api('mcd-converter-status');
  const blender=(status.blender&&status.blender.path)||'';
  hubModal('Blender to MCD converter',`
    <div class="hub-toolbar">
      <button class="button" id="mcd-inspect">Inspect mapping</button>
      <button class="button primary" id="mcd-convert">Convert to MCD</button>
      <span class="badge" id="mcd-state">${status.blender?esc('Blender found ('+status.blender.origin+')'):'Blender not found'}</span>
    </div>
    <p class="project-note">Writes a complete <strong>.mcd</strong> copy from a Blender file and the original game MCD it was edited from. Geometry, UVs, normals and skin are rebuilt while the source container (materials, bones, morphs, trailing blocks) is preserved byte-for-byte. The source file and the game installation are never modified. Meshes that are missing from the blend, carry morph targets, or reference unknown bones are skipped and listed below.</p>
    <div class="tool-card">
      <label class="field"><span>Original source MCD</span><input id="mcd-source" type="text" placeholder="C:\\...\\Characters\\...\\BaseModel\\baseModel.mcd"></label>
      <label class="field"><span>Blender file</span><input id="mcd-blend" type="text" placeholder="D:\\...\\movepack_125.blend"></label>
      <label class="field"><span>Output folder (optional)</span><input id="mcd-output" type="text" placeholder="${esc(status.default_output||'')}"></label>
      <label class="field"><span>Blender executable</span><input id="mcd-blender" type="text" value="${esc(blender)}" placeholder="C:\\Program Files\\Blender Foundation\\Blender 4.5\\blender.exe"></label>
      <div class="hub-toolbar">
        <button class="button small" id="mcd-set-blender">Use this blender.exe</button>
        <span class="project-note" style="margin:0">Leave the output folder empty to convert into ${esc(status.default_output||'Exports/Models')}.</span>
      </div>
    </div>
    <div id="mcd-report"></div>`,'mcd-converter');
  const inputs=()=>({source:$('#mcd-source').value.trim(),blend:$('#mcd-blend').value.trim(),
    output:$('#mcd-output').value.trim(),blender:$('#mcd-blender').value.trim()});
  const badge=state=>{
    const label={ready:'Ready',morph:'Morphs — skipped',duplicate:'Duplicate name',unmatched:'No Blender mesh'}[state]||state;
    const kind=state==='ready'?'badge':'badge error';
    return `<span class="${kind}">${esc(label)}</span>`;
  };
  const renderInspect=data=>{
    const source=data.source, blend=data.blend;
    const container=source.container||{plain:true};
    const containerText=container.plain
      ? 'plain MCD / MDL v47'
      : `wrapped ${esc(container.wrapper)} — length- and layout-preserving edits only (no verified wrapper writer)`;
    const rows=data.mapping.map(m=>`<tr>
      <td>${esc(m.name)}</td><td>${badge(m.status)}</td>
      <td>${m.blend_object?esc(m.blend_object):'—'}</td>
      <td>${m.blend_vertices!=null?m.blend_vertices.toLocaleString():'—'}</td>
      <td>${source.meshes[m.index].vertices.toLocaleString()}</td>
      <td>${source.meshes[m.index].uv_channels}/${m.uv_channels??'—'}</td>
      <td>${esc(m.reason||'')}</td></tr>`).join('');
    return `<h3>Source and Blender pairing</h3>
      <p class="project-note">Source: ${esc(source.path)} · ${source.bones} bones · ${source.materials.length} materials · container: <strong>${containerText}</strong> · ${(container.trailing_bytes||0).toLocaleString()} trailing bytes. Blend: ${esc(blend.path)} (Blender ${esc(blend.blender||'?')}, ${blend.groups} vertex groups). ${esc(data.blender.path)}</p>
      <div class="hub-table"><table><thead><tr><th>Source mesh</th><th>Status</th><th>Blender object</th><th>Blend verts</th><th>Source verts</th><th>UV src/blend</th><th>Note</th></tr></thead><tbody>${rows||'<tr><td colspan="7">No meshes</td></tr>'}</tbody></table></div>`;
  };
  const renderConvert=data=>{
    const converted=(data.converted||[]).map(c=>`<tr><td>${esc(c.mesh)}</td><td>${c.vertices.toLocaleString()} verts · ${c.faces.toLocaleString()} tris</td>
      <td>${c.uv_seams?c.uv_seams+' seam vertex(vices) collapsed':'—'}</td>
      <td>${c.ignored_helper_groups?'ignored ' + esc(c.ignored_helper_groups.join(', ')):'—'}</td></tr>`).join('');
    const skipped=(data.skipped||[]).map(s=>`<tr><td>${esc(s.mesh)}</td><td class="error-text">${esc(s.reason)}</td></tr>`).join('');
    return `<h3>Converted MCD</h3>
      <p class="project-note"><strong>${esc(data.output)}</strong> · ${prettyBytes(data.bytes)} · from ${esc(data.source)}${data.container&&!data.container.plain?` · wrapped ${esc(data.container.wrapper)} (layout preserved)`:''}</p>
      <div class="hub-table"><table><thead><tr><th>Mesh</th><th>Geometry</th><th>UV</th><th>Notes</th></tr></thead><tbody>${converted||'<tr><td colspan="4">Nothing converted</td></tr>'}</tbody></table></div>
      ${skipped?`<div class="hub-table"><table><thead><tr><th>Skipped mesh</th><th>Reason</th></tr></thead><tbody>${skipped}</tbody></table></div>`:''}`;
  };
  bind('mcd-set-blender',async()=>{
    const saved=await api('mcd-converter-blender',{path:$('#mcd-blender').value.trim()});
    $('#mcd-blender').value=(saved.blender&&saved.blender.path)||'';
    $('#mcd-state').textContent=saved.blender?('Blender found ('+saved.blender.origin+')'):'Blender not found';
    notify('Blender path saved for Forge');
  });
  bind('mcd-inspect',async()=>{
    $('#mcd-report').innerHTML='<p class="project-note">Running Blender to inspect the blend…</p>';
    const data=await api('mcd-inspect',inputs());
    $('#mcd-report').innerHTML=renderInspect(data);
  });
  bind('mcd-convert',async()=>{
    $('#mcd-report').innerHTML='<p class="project-note">Converting: Blender export, mesh splice, validation…</p>';
    const data=await api('mcd-convert',inputs());
    $('#mcd-report').innerHTML=renderConvert(data);
    notify('Converted '+(data.converted||[]).length+' mesh(es) to '+data.output);
  });
}
