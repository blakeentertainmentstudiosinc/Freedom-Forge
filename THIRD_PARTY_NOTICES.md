# Third-party notices

The bundled prop designer is **PropSetEditor by Robert, a Tribute modder**,
originally hosted at [propseteditor.com](https://propseteditor.com/).
The bundled prop designer is adapted from [PropSetEditor](https://propseteditor.com/).
Its code, catalogs, models, textures and match layouts remain upstream work.
Forge integration changes do not transfer ownership. Retrieval fingerprints are
in `web/props/SOURCE_MANIFEST.json`; shipped file fingerprints are in
`BUILD_MANIFEST.json`.

Complete included dependency licenses:

- Python: `runtime/python/LICENSE.txt`
- Microsoft WebView2 SDK: `desktop/MICROSOFT_LICENSE.txt` and
  `desktop/MICROSOFT_NOTICE.txt`
- Microsoft WebView2 runtime: license files retained inside
  `runtime/WebView2-x64.cab`, extracted on first launch
- FlatBuffers: `vendor/FLATBUFFERS_LICENSE.txt`
- Three.js: `web/props/vendor/three@0.170.0/LICENSE.txt`
- three-mesh-bvh: `web/props/vendor/three-mesh-bvh@0.9.15/LICENSE.txt`
- Rapier: `web/props/vendor/@dimforge/rapier3d-compat@0.19.3/LICENSE.txt`
- mp4-muxer: `web/props/vendor/mp4-muxer@5.1.3/LICENSE.txt`

The supplied animation codec, CAM/ADEF references and skeletons retain their
respective ownership. `resources/RUNTIME_SOURCES.json` and
`project_sources/SOURCE_INDEX.json` record sources and included paths.


## Aurora CAK Foundry MIT source adaptation

See `catalogs/AURORA_SOURCE_NOTICE.md` for the MIT license, upstream source identification, and attribution for FDIR 9.9 catalog logic and the path-hash lookup. Forge uses the adapted MIT-licensed CAK code directly; no Aurora helper executable is included.


CakeHook and mod_menu plugins: included unchanged from the user-supplied project sources. Their original authors retain ownership. The separately authored DirectInput proxy and its complete build source are included under Support/Loader_Source. These plugins depend on the Microsoft Visual C++ x64 runtime.


## Shared viewer runtime (0.8.76)

Three.js 0.187.0 and Rapier 0.21.0 are bundled with their original licenses in `web/props/vendor`. The shared ring/ropes, primitive prop scene, articulated body, model UI and retargeting integration were authored for this update. They do not contain recovered native game model geometry. Targeted Tribute/CakeView evidence is in `Developer/Recovered_Formats`; original ownership remains with the respective authors.

## Standard model import (0.8.77)

FBXLoader, GLTFLoader, SkeletonUtils, BufferGeometryUtils and NURBS helpers are from the bundled Three.js 0.187.0 release, under its MIT license. The bundled fflate 0.8.3 module retains its MIT license notice in `web/props/vendor/fflate.module.js`.
