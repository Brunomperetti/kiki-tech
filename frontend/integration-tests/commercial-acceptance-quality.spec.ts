import {test, expect, type Page} from "@playwright/test";
test.skip(process.env.KIKI_ENRICHMENT_SCENARIO !== "offline-evidence-ai", "Sólo reconstrucción declarada y PostgreSQL sintético");
test.setTimeout(180000);
async function get(page:Page,path:string){const r=await page.request.get(path,{headers:{"X-Kiki-UI":"v2"}});expect(r.status(),await r.text()).toBe(200);return r.json();}
test("export auténtico → proyección declarada → revisión → borrador → envío simulado oculto",async({page,context},info)=>{
 const id="9204149"; // Same exact variant: desktop creates, mobile recovers and updates hidden.
 await context.route("**/*",r=>{if(new URL(r.request().url()).origin!=="https://127.0.0.1:8443")throw new Error("Ningún proveedor real autorizado");return r.continue();});
 page.on("dialog",d=>void d.accept());
 await page.goto("/v2/");await page.getByLabel("Usuario",{exact:true}).fill("operador-prueba");await page.getByLabel("Contraseña",{exact:true}).fill("solo-datos-sinteticos");await page.getByRole("button",{name:"Ingresar",exact:true}).click();
 await page.locator("#integration-search").fill(id);await page.getByRole("button",{name:"Buscar",exact:true}).click();await page.locator(`[data-ecomm-id="${id}"]`).getByRole("checkbox").check();
 const flow=page.getByTestId("commercial-three-step");await flow.getByRole("button",{name:"Completar productos",exact:true}).click();
 const created=page.waitForResponse(r=>r.url().endsWith("/commercial-flow")&&r.request().method()==="POST");await flow.getByRole("button",{name:"Confirmar y completar"}).click();const job=await(await created).json();
 const root=`/api/ecomm-app/workspace/commercial-flow/${job.id}`;
 const card=flow.getByTestId(`simple-card-${id}`);await expect(card.getByRole("button",{name:"Aprobar ficha",exact:true})).toBeEnabled({timeout:120000});
 const research=card.getByTestId("openai-web-research");await research.locator(":scope > summary").click();await expect(research).toContainText("PRUEBA SINTÉTICA");await expect(research.getByTestId("source-accounting")).toContainText("1 URLs únicas");
 const detail=await get(page,root);const diag=detail.research_diagnostics.items[0];expect(diag.source_accounting.claim_associated_unique_urls).toBe(1);expect(diag.source_accounting.verified_web_sources).toBe(0);expect(diag.documents_recovered).toBe(0);expect(diag.quality.state).toBe("PARTIAL");
 expect(diag.commercial_values.description.toLowerCase()).toContain("consistencia dura");expect(diag.commercial_values.details.length).toBeLessThan(diag.commercial_values.description.length);expect(diag.commercial_values.seo_keywords.toLowerCase()).not.toMatch(/almendra|miel/);expect(diag.commercial_values.manufacturer).toBeUndefined();expect(diag.commercial_values.brand).toBeUndefined();
 const cards=await get(page,root+"/cards");const displayed=cards.items[0].web_research.field_references;expect(diag.commercial_fields_recovered).toBe(Object.keys(diag.commercial_values).length);expect(Object.fromEntries(Object.entries(displayed).map(([k,v])=>[k,(v as {value:string}).value]))).toEqual(diag.commercial_values);
 const before=await get(page,`/api/ecomm-app/workspace/${id}`);expect(before.version).toBeGreaterThanOrEqual(0);
 if(detail.items[0].automation.openai_cache_reused){
  // Receipt ownership is never transferred to a cache-consuming batch.
  await expect(research.getByRole("button",{name:"Revalidar respuesta guardada · sin nueva consulta paga"})).toHaveCount(0);
 }else{
  await research.getByRole("button",{name:"Revalidar respuesta guardada · sin nueva consulta paga"}).click();
  await expect(research).toContainText("Respuesta guardada revalidada");const replay=await get(page,root);expect(replay.items[0].automation.openai_research.usage).toEqual(detail.items[0].automation.openai_research.usage);expect(replay.items[0].automation.openai_research.researched_at).toBe(detail.items[0].automation.openai_research.researched_at);
 }
 await card.getByLabel(`Categoría Tiendanube ${id}`,{exact:true}).selectOption("36135805");await card.getByLabel(`Subcategoría Tiendanube ${id}`,{exact:true}).selectOption("42181161");
 await card.screenshot({path:`artifacts/acceptance-quality-${info.project.name}.png`});
 await card.getByRole("button",{name:"Aprobar ficha",exact:true}).click();await expect(card).toContainText(/Aprobada y guardada|Revisada · se conservaron los valores/);
 const saved=await get(page,`/api/ecomm-app/workspace/${id}`);expect(saved.fields.description.toLowerCase()).toContain("consistencia dura");expect(saved.fields.description).not.toContain("60%");expect(saved.fields.seo_keywords.toLowerCase()).not.toMatch(/almendra|miel/);
 await page.reload();await expect(page.getByTestId(`simple-card-${id}`)).toContainText(/Aprobada y guardada|Revisada · se conservaron los valores/);expect((await get(page,`/api/ecomm-app/workspace/${id}`)).version).toBe(saved.version);
 const preparing=page.waitForResponse(r=>r.url().endsWith("/sends/preview")&&r.request().method()==="POST");
 await flow.getByRole("button",{name:"Enviar a Tiendanube",exact:true}).click();const preview=await(await preparing).json();expect(preview.blocked).toEqual([]);await flow.getByRole("button",{name:"Confirmar envío de 1 fichas"}).click();await expect(flow).toContainText("Enviado y verificado · oculto · Comprobante",{timeout:15000});
 const review=await get(page,root+"/review");const receipt=review.items[0].submissions[0];expect(receipt.result_state).toBe("SUCCEEDED_VERIFIED");expect(receipt.verification.actual.visibility).toBe("hidden");expect(receipt.field_plan.variant).not.toHaveProperty("stock");expect(receipt.field_plan.variant).not.toHaveProperty("price");
 await flow.screenshot({path:`artifacts/acceptance-quality-sent-${info.project.name}.png`});
});
