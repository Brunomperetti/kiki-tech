import { build } from "esbuild";
import { createRequire } from "node:module";
const result = await build({
  bundle: true, write: false, platform: "node", format: "cjs",
  define: { __KIKI_PRODUCTION__: "true" }, loader: { ".css": "empty" },
  jsx: "automatic", packages: "external",
  stdin: { resolveDir: process.cwd(), loader: "jsx", contents: `
    import assert from "node:assert/strict";
    import { renderToStaticMarkup } from "react-dom/server";
    import { ConnectionCenter } from "./src/integration/ConnectionCenter";
    import { configureRuntime } from "./src/integration/runtime";
    for (const [flag, synthetic, connected, busy, allowed] of [
      [true,false,true,"",true], [false,false,true,"",false],
      [true,true,true,"",false], [true,false,false,"",false],
      [true,false,true,"oauth",false],
    ]) {
      configureRuntime({ contract:"kiki-same-origin-v2-1", enabled:true,
        legacy_path:"/dashboard-classic", synthetic, writes:false, connections:false,
        ecomm_manual_refresh:false, documents:false, document_upload:false,
        document_fetch:false, channels:false, batches:false, executor:false,
        openai_configured:false, openai_generation:false, external_research:false,
        evidence_openai_generation:false, missing_schema:{core:[],documents:[],batches:[]},
        ml_reconnect:flag });
      const data = {synthetic, actions_enabled:false, external_oauth_allowed:false,
        ml:{connected,token_expired:true}, ecomm:{api_configured:true,next_updates:[]}, tn:{}};
      const html = renderToStaticMarkup(<ConnectionCenter data={data} busy={busy} onOperate={()=>{}} />);
      const button = html.match(/<button[^>]*>(?:Reconectar|Conectar) Mercado Libre/)[0];
      assert.equal(!button.includes("disabled"), allowed);
      assert.match(html, /<button[^>]*disabled[^>]*>Actualizar publicaciones/);
      assert.match(html, /<input[^>]*type="file"[^>]*disabled/);
    }
  ` },
});
new Function("require", result.outputFiles[0].text)(createRequire(import.meta.url));
