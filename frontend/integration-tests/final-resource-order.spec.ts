import { test, expect, type Page } from "@playwright/test";
test.skip(process.env.KIKI_ENRICHMENT_SCENARIO !== "offline-evidence-ai", "Sólo PostgreSQL aislado y originales sintéticos");
test.setTimeout(180000);
async function call(page: Page, path: string, body?: unknown) {
  const headers: Record<string, string> = {"X-Kiki-UI": "v2"};
  if (body !== undefined) {
    const me = await (await page.request.get("/api/auth/me", {headers})).json();
    headers["X-CSRF-Token"] = me.csrf_token;
  }
  const r = body === undefined ? await page.request.get(path, {headers}) : await page.request.post(path, {headers, data: body});
  expect(r.status(), await r.text()).toBe(200);
  return r.json();
}
test("orden multimedia autorizado persiste sin aprobar ni escribir al proveedor", async ({page, context}, info) => {
  const id = info.project.name === "desktop" ? "9104011" : "9104012";
  await context.route("**/*", r => {
    if (new URL(r.request().url()).origin !== "https://127.0.0.1:8443") throw new Error("Ninguna descarga externa autorizada");
    return r.continue();
  });
  page.on("dialog", d => void d.accept());
  await page.goto("/v2/");
  await page.getByLabel("Usuario", {exact: true}).fill("operador-prueba");
  await page.getByLabel("Contraseña", {exact: true}).fill("solo-datos-sinteticos");
  await page.getByRole("button", {name: "Ingresar", exact: true}).click();
  await expect(page.locator("#integration-search")).toBeVisible();
  const base = `/api/ecomm-app/workspace/${id}`;
  let saved = await call(page, base);
  // Isolated fixture cleanup makes repeated browser runs independent; no provider call.
  if (saved.fields.media.length) saved = await call(page, base, {fields: {...saved.fields, media: []}, status: "DRAFT", expected_version: saved.version});
  const evidence = await call(page, base + "/evidence");
  const urls = [1, 2].map(n => `https://fabricante-stage4.invalid/recursos/${id}-orden-${n}.jpg`);
  const quote = `Autoriza el uso comercial de ${urls.join(" y ")} para esta presentación exacta.`;
  const html = `<html><main><h1>${saved.source.product_name}</h1><div itemscope itemtype="https://schema.org/Product"><span itemprop="name">${saved.source.product_name}</span><span itemprop="size">250 g</span>${urls.map(u => `<img itemprop="image" src="${u}"/>`).join("")}</div><p>${quote}</p></main></html>`;
  await call(page, base + "/documents/import", {kind: "FILE", web_snapshot: true, expected_version: evidence.version, filename: "permisos-orden-sinteticos.html", content_type: "text/html", content_base64: Buffer.from(html).toString("base64"), reference_url: `https://fabricante-stage4.invalid/producto/${id}/orden/`, provenance_note: "Original SINTÉTICO para probar derechos y orden, no permiso real del cliente.", declared_consulted_at: new Date().toISOString(), authorized_local_processing: true});
  await page.locator("#integration-search").fill(id);
  await page.getByRole("button", {name: "Buscar", exact: true}).click();
  await page.locator(`[data-ecomm-id="${id}"]`).getByRole("checkbox").check();
  const flow = page.getByTestId("commercial-three-step");
  await flow.getByText("Opciones de investigación y consumo", {exact: true}).click();
  await flow.getByLabel("Proveedor de investigación").selectOption("TAVILY");
  await flow.getByRole("button", {name: "Completar productos", exact: true}).click();
  const response = page.waitForResponse(r => r.url().endsWith("/commercial-flow") && r.request().method() === "POST");
  await flow.getByRole("button", {name: "Confirmar y completar"}).click();
  const job = await (await response).json();
  const card = flow.getByTestId(`simple-card-${id}`);
  await expect(card.getByRole("button", {name: "Aprobar ficha", exact: true})).toBeEnabled({timeout: 120000});
  const resource = `/api/ecomm-app/workspace/commercial-flow/${job.id}/resources/${id}`;
  let registry = await call(page, resource);
  const doc = registry.documents.find((d: {sections: {text: string}[]}) => d.sections.some(s => s.text.includes(quote)));
  expect(doc).toBeTruthy();
  const section = doc.sections.find((s: {text: string}) => s.text.includes(quote));
  for (const url of urls) {
    registry = await call(page, resource);
    const currentDoc = registry.documents.find((d: {id: string}) => d.id === doc.id);
    await call(page, resource + "/add", {url, kind: "IMAGE", document_id: doc.id, document_version: currentDoc.version, expected_version: registry.workspace_version, confirm: true});
    registry = await call(page, resource);
    const reviewedDoc = registry.documents.find((d: {id: string}) => d.id === doc.id);
    await call(page, resource + "/rights", {ecomm_id: id, expected_dossier_version: registry.dossier_version, expected_workspace_version: registry.workspace_version, document_id: doc.id, document_version: reviewedDoc.version, media_url: url, media_kind: "IMAGE", source_url: doc.source_url, location: section.location, quote, reason: "Revisión SINTÉTICA del permiso comercial literal de ambos recursos.", decision: "APPROVED", licence_basis: "OWNER_AUTHORIZATION", valid_until: "2030-12-31T23:59:59Z", confirm: true});
  }
  // Reproduce a provider keeping discovery order while workspace order changes.
  // Only reorder candidates; entries, data, auth, persistence and API stay real.
  await page.route(`**${resource}`, async route => {
    if (route.request().method() !== "GET") return route.continue();
    const response = await route.fetch();
    const body = await response.json();
    body.candidates.sort((a: {url: string}, b: {url: string}) => a.url.localeCompare(b.url));
    await route.fulfill({response, json: body});
  });
  await page.reload();
  const panel = page.getByTestId(`resources-${id}`);
  await panel.locator("summary").first().click();
  const second = panel.locator(`.commercial-media[data-media-url="${urls[1]}"]`);
  await expect(second.getByRole("button", {name: "Subir imagen", exact: true})).toBeEnabled();
  await second.getByRole("button", {name: "Subir imagen", exact: true}).click();
  await expect.poll(async () => (await call(page, base)).fields.media.map((m: {url: string}) => m.url)).toEqual([urls[1], urls[0]]);
  const savedRows = panel.locator('.commercial-media[data-media-saved="true"]');
  await expect.poll(async () => savedRows.evaluateAll(rows => rows.map(r => r.getAttribute("data-media-url")))).toEqual([urls[1], urls[0]]);
  await expect(second.getByRole("button", {name: "Subir imagen", exact: true})).toBeDisabled();
  await expect(second).toContainText("Imagen principal del borrador");
  await second.getByRole("button", {name: "Bajar imagen", exact: true}).click();
  await expect.poll(async () => savedRows.evaluateAll(rows => rows.map(r => r.getAttribute("data-media-url")))).toEqual([urls[0], urls[1]]);
  await second.getByRole("button", {name: "Subir imagen", exact: true}).click();
  await expect.poll(async () => savedRows.evaluateAll(rows => rows.map(r => r.getAttribute("data-media-url")))).toEqual([urls[1], urls[0]]);
  await page.reload();
  const current = await call(page, base);
  expect(current.fields.media[0].url).toBe(urls[1]);
  expect(current.status).toBe("DRAFT");
  const finalPanel=page.getByTestId(`resources-${id}`);
  await finalPanel.locator("summary").first().click();
  await finalPanel.getByText("Incorporar imagen o video manualmente",{exact:true}).click();
  const manual=`https://fabricante-stage4.invalid/recursos/${id}-manual.mp4`;
  await finalPanel.getByLabel("URL del recurso manual",{exact:true}).fill(manual);
  await finalPanel.getByLabel("Descripción del recurso manual",{exact:true}).fill("Video sintético pendiente de permiso");
  await finalPanel.getByLabel("Tipo de recurso manual",{exact:true}).selectOption("VIDEO");
  await finalPanel.getByLabel("Documento de procedencia manual",{exact:true}).selectOption(doc.id);
  await finalPanel.getByRole("button",{name:"Registrar recurso pendiente",exact:true}).click();
  const pending=finalPanel.locator(`.commercial-media[data-media-url="${manual}"]`);
  await expect(pending.getByRole("button",{name:"Vista previa autorizada",exact:true})).toBeDisabled();
  const registered=await call(page,base);
  expect(registered.fields.media.at(-1).url).toBe(manual);
  expect(registered.fields.media[0].url).toBe(urls[1]);
  const permissions=await call(page,resource);
  expect(permissions.entries.find((r:{url:string})=>r.url===manual).state).toBe("NO_PERMISSION");
  await page.getByTestId(`simple-card-${id}`).screenshot({path: `artifacts/final-resource-order-${info.project.name}.png`});
});
