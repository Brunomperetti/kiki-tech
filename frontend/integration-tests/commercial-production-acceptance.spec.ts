import { test, expect, type Page } from "@playwright/test";
import { writeFile, rm } from "node:fs/promises";

test.skip(process.env.KIKI_ENRICHMENT_SCENARIO !== "offline-evidence-ai", "Sólo PostgreSQL descartable y originales sintéticos");
test.setTimeout(240000);
const root="/api/ecomm-app/workspace/commercial-flow";
async function read(page: Page,path: string) {
  const response=await page.request.get(path,{headers:{"X-Kiki-UI":"v2"}});
  expect(response.status(),await response.text()).toBe(200);
  return response.json();
}

test("ficha existente: enriquecimiento aprobado idéntico en editor, preview, envío y lectura remota oculta",async ({page,context},info)=>{
  const id=info.project.name==="desktop"?"9104015":"9104016";
  await context.route("**/*",route=>{
    if(new URL(route.request().url()).origin!=="https://127.0.0.1:8443")throw new Error("Proveedor real no autorizado");
    return route.continue();
  });
  page.on("dialog",dialog=>void dialog.accept());
  await page.goto("/v2/");
  await page.getByLabel("Usuario",{exact:true}).fill("operador-prueba");
  await page.getByLabel("Contraseña",{exact:true}).fill("solo-datos-sinteticos");
  await page.getByRole("button",{name:"Ingresar",exact:true}).click();
  await page.locator("#integration-search").fill(id);
  await page.getByRole("button",{name:"Buscar",exact:true}).click();
  await page.locator(`[data-ecomm-id="${id}"]`).getByRole("checkbox").check();
  const flow=page.getByTestId("commercial-three-step");
  // Exercise the preserved documentary mode explicitly; it is never an OpenAI fallback.
  await flow.getByText("Opciones de investigación y consumo", {exact:true}).click();
  await flow.getByLabel("Proveedor de investigación").selectOption("TAVILY");
  await flow.getByRole("button",{name:"Completar productos",exact:true}).click();
  const starting=page.waitForResponse(r=>r.url().endsWith(root)&&r.request().method()==="POST");
  await flow.getByRole("button",{name:"Confirmar y completar"}).click();
  const job=await (await starting).json();
  const card=flow.getByTestId(`simple-card-${id}`);
  await expect(card.getByRole("button",{name:"Aprobar ficha",exact:true})).toBeEnabled({timeout:120000});
  await card.getByLabel(`Categoría Tiendanube ${id}`,{exact:true}).selectOption("10");
  await card.getByLabel(`Subcategoría Tiendanube ${id}`,{exact:true}).selectOption("11");
  await card.getByRole("button",{name:"Aprobar ficha",exact:true}).click();
  await expect(card).toContainText("Aprobada y guardada");
  const initial=await read(page,`/api/ecomm-app/workspace/${id}`);
  async function send() {
    const preparing=page.waitForResponse(r=>r.url().endsWith("/sends/preview")&&r.request().method()==="POST");
    await flow.getByRole("button",{name:"Enviar a Tiendanube",exact:true}).click();
    const preview=await (await preparing).json();
    expect(preview.blocked).toEqual([]);
    expect(preview.items).toHaveLength(1);
    await flow.getByRole("button",{name:"Confirmar envío de 1 fichas"}).click();
    let receipt:any;
    await expect.poll(async()=>{
      const current=await read(page,`${root}/${job.id}/review`);
      receipt=current.items[0].submissions[0];
      return receipt.result_state;
    },{timeout:120000}).toBe("SUCCEEDED_VERIFIED");
    expect(receipt.verification.actual.visibility).toBe("hidden");
    expect(receipt.catalog_detail_updated).toBe(true);
    const latest=await read(page,`${root}/${job.id}/review`);
    expect(latest.items[0].channel_differences.state).toBe("CAPTURED");
    expect(latest.items[0].channel_differences.fields.find((f:{field:string})=>f.field==="description").different).toBe(false);
    expect(receipt.verification.actual.description).toEqual(preview.items[0].payload_preview.description);
    expect(receipt.field_plan.variant).not.toHaveProperty("price");
    expect(receipt.field_plan.variant).not.toHaveProperty("stock");
    expect(receipt.field_plan.images).toEqual([]);
    return {preview:preview.items[0],receipt};
  }
  const created=await send();
  expect(created.receipt.operation).toBe("CREATE_HIDDEN");
  // Reuse a previously saved insufficient HTML. No second download or job.
  const documents=card.getByTestId(`document-tools-${id}`);
  await documents.locator("summary").first().click();
  const original=documents.locator(".commercial-document").filter({hasText:`legacy-h5-synthetic-${id}.html`});
  await expect(original).toContainText("INSUFFICIENT_DATA");
  await original.getByRole("button",{name:"Reprocesar original guardado",exact:true}).click();
  await expect(original).toContainText("TEXT_EXTRACTED");
  await original.getByText("Identidad y citas del original",{exact:true}).click();
  await original.getByRole("checkbox").check();
  await original.getByRole("button",{name:"Confirmar correspondencia documental",exact:true}).click();
  await expect(original).toContainText("REVIEWED");
  const alternative=card.getByText("Resolver datos diferentes desde esta ficha",{exact:true});
  // The fixture deliberately has two contradictory originals. Wait for the
  // refreshed card instead of skipping human source selection during its load.
  await expect(alternative).toBeVisible();
  await alternative.click();
  const source=card.locator("section").filter({has:page.locator("b",{hasText:`legacy-h5-synthetic-${id}.html`})}).filter({has:page.getByRole("button",{name:"Usar estos datos para revisar"})}).last();
  await source.getByRole("button",{name:"Usar estos datos para revisar"}).click();
  const description=card.getByRole("textbox",{name:`Descripción ${id}`,exact:true});
  await expect(description).not.toHaveValue(initial.fields.description);
  await expect(description).toHaveValue(/Ingredientes/);
  await card.getByRole("checkbox",{name:`Agregar tags aprobados ${id}`,exact:true}).check();
  await card.screenshot({path:`artifacts/production-acceptance-comparison-${info.project.name}.png`});
  await card.getByRole("button",{name:"Aprobar ficha",exact:true}).click();
  await expect(card).toContainText("Aprobada y guardada");
  const saved=await read(page,`/api/ecomm-app/workspace/${id}`);
  expect(saved.fields.description).not.toBe(initial.fields.description);
  expect(saved.fields.description).toContain("Ingredientes");
  const updated=await send();
  expect(updated.receipt.operation).toBe("UPDATE_CONTENT");
  expect(updated.receipt.target_product_id).toBe(created.receipt.target_product_id);
  expect(updated.receipt.verification.actual.categories).toEqual([10,11]);
  expect(updated.receipt.verification.actual.tags).toBe(updated.preview.payload_preview.tags);
  expect(updated.receipt.verification.actual.tags).toBeTruthy();
  const media=card.getByTestId(`resources-${id}`);
  await media.locator("summary").first().click();
  // Browser-side 409 transport double, explicitly not a manufacturer failure.
  let failedRequests=0;
  await page.route(`**/resources/${id}/preview`,route=>{
    failedRequests++;
    return route.fulfill({status:409,contentType:"application/json",body:JSON.stringify({detail:"Falta política de acceso: revisá las condiciones de la fuente"})});
  });
  await media.getByRole("button",{name:"Ver miniatura candidata"}).first().click();
  await expect(media.getByRole("alert")).toContainText("Falta política de acceso");
  await media.getByRole("button",{name:"Actualizar recursos",exact:true}).click();
  await expect(media.getByRole("alert")).toContainText("Falta política de acceso");
  expect(failedRequests).toBe(1);
  await card.screenshot({path:`artifacts/production-acceptance-feedback-${info.project.name}.png`});
  await writeFile(`artifacts/production-acceptance-${info.project.name}.json`,JSON.stringify({synthetic:true,production_accessed:false,ecomm_id:id,before:initial.fields.description,approved:saved.fields.description,created,updated,same_product_id:true,thumbnail_error_transport:"browser-side synthetic 409",automatic_retries:0},null,2));
  const control="../.integration-runtime/api/commercial-acceptance-control.json";
  try {
    for(const visibility of ["visible","unlisted","unknown"]){
      await writeFile(control,JSON.stringify({product_id:updated.receipt.target_product_id,visibility}));
      const blocked=page.waitForResponse(r=>r.url().endsWith("/sends/preview")&&r.request().method()==="POST");
      await flow.getByRole("button",{name:"Enviar a Tiendanube",exact:true}).click();
      const result=await (await blocked).json();
      expect(result.items).toEqual([]);
      expect(result.blocked).toHaveLength(1);
      await expect(flow.getByLabel("Confirmación de envío a Tiendanube")).toContainText("Bloqueado");
    }
    await flow.screenshot({path:`artifacts/production-acceptance-blocked-${info.project.name}.png`});
  } finally { await rm(control,{force:true}); }
  await page.reload();
  expect((await read(page,`/api/ecomm-app/workspace/${id}`)).fields.description).toBe(saved.fields.description);
});
