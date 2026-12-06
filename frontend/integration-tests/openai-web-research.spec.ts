import { test, expect } from "@playwright/test";
test.skip(process.env.KIKI_ENRICHMENT_SCENARIO !== "offline-evidence-ai", "Sólo transporte OpenAI sintético y PostgreSQL descartable");
test.setTimeout(180000);
for (const mode of ["native", "source-reference"] as const) {
test(`OpenAI ${mode}: investigar, revisar, aprobar y recuperar sin originales falsos`, async ({ page, context }, info) => {
  const id = mode === "native" ? (info.project.name === "desktop" ? "9104007" : "9104008") : (info.project.name === "desktop" ? "9104009" : "9104010");
  await context.route("**/*", route => {
    if (new URL(route.request().url()).origin !== "https://127.0.0.1:8443") throw new Error("Proveedor real prohibido en integración");
    return route.continue();
  });
  page.on("dialog", d => void d.accept());
  // Simulate the durable previous lot that the page restores before selection.
  // The new research still uses the actual isolated backend and its fixture.
  const oldId = "00000000-0000-4000-8000-000000000099";
  const paused = { id: oldId, revision: 1, items: [{ ecomm_id: "9104999", state: "PENDING" }], commercial_flow: { simple: true, paused: true }, research_provider: "TAVILY" };
  await page.route("**/api/ecomm-app/workspace/commercial-flow", async route => {
    if (route.request().method() !== "GET") return route.continue();
    await route.fulfill({ headers: { "X-Kiki-UI-Contract": "kiki-same-origin-v2-1", "X-Kiki-Environment": "local-synthetic" }, json: { items: [paused] } });
  });
  await page.route(`**/api/ecomm-app/workspace/commercial-flow/${oldId}/cards`, route =>
    route.fulfill({ headers: { "X-Kiki-UI-Contract": "kiki-same-origin-v2-1", "X-Kiki-Environment": "local-synthetic" }, json: { items: [], job: paused, source_access_policies: [] } }));
  await page.goto("/v2/");
  await page.getByLabel("Usuario", { exact: true }).fill("operador-prueba");
  await page.getByLabel("Contraseña", { exact: true }).fill("solo-datos-sinteticos");
  await page.getByRole("button", { name: "Ingresar", exact: true }).click();
  await expect(page.locator("#integration-search")).toBeVisible();
  const before = await (await page.request.get(`/api/ecomm-app/workspace/${id}/evidence`, { headers: { "X-Kiki-UI": "v2" } })).json();
  const beforeSaved = await (await page.request.get(`/api/ecomm-app/workspace/${id}`, { headers: { "X-Kiki-UI": "v2" } })).json();
  await page.locator("#integration-search").fill(id);
  await page.getByRole("button", { name: "Buscar", exact: true }).click();
  await page.locator(`[data-ecomm-id="${id}"]`).getByRole("checkbox").check();
  const flow = page.getByTestId("commercial-three-step");
  await expect(flow).toContainText("Lote anterior pausado");
  // Completar defaults to the automatic OpenAI pipeline; no tool activation.
  await expect(flow.getByLabel("Proveedor de investigación")).toHaveValue("OPENAI_WEB_SEARCH");
  await expect(flow).toContainText("No se consumirá Tavily");
  await flow.getByRole("button", { name: "Completar productos", exact: true }).click();
  const started = page.waitForResponse(r => r.url().endsWith("/commercial-flow") && r.request().method() === "POST");
  await flow.getByRole("button", { name: "Confirmar y completar" }).click();
  const job = await (await started).json();
  expect(job.research_provider).toBe("OPENAI_WEB_SEARCH");
  const card = flow.getByTestId(`simple-card-${id}`);
  await expect(card.getByRole("button", { name: "Aprobar ficha", exact: true })).toBeEnabled({ timeout: 120000 });
  const research = card.getByTestId("openai-web-research");
  await research.locator(":scope > summary").click();
  await expect(research).toContainText("PRUEBA SINTÉTICA");
  await expect(research.getByTestId("automatic-editorial")).toContainText("Lista para revisión humana");
  await expect(research.getByTestId("automatic-editorial")).toContainText("1100 tokens de entrada");
  await expect(card).toContainText("Ficha redactada");
  const beforeApproval = await (await page.request.get(`/api/ecomm-app/workspace/${id}`, { headers: { "X-Kiki-UI": "v2" } })).json();
  expect(beforeApproval.fields).toEqual(beforeSaved.fields);
  expect(beforeApproval.version).toBe(beforeSaved.version);
  await expect(research).toContainText("ingredients");
  if (mode === "source-reference") {
    await expect(research).toContainText("sin anotación nativa");
    await research.getByTestId("web-not-applicable").locator("summary").click();
    await expect(research.getByTestId("web-not-applicable")).toContainText("Declaración del modelo, no decisión aprobada");
    await expect(research).toContainText("missing: formato alternativo normalizado");
    await expect(research).toContainText("Documento específico pendiente");
    await expect(research.getByTestId("web-research-coverage")).toContainText("12 referencias web informadas");
    await research.getByTestId("held-web-claims").locator(":scope > summary").click();
    await expect(research.getByTestId("held-web-claims")).toContainText("Ayuda a las articulaciones");
    await expect(research.getByTestId("held-web-claims")).toContainText("Declaración vigente de alérgenos");
    await expect(research).toContainText("La coincidencia de URL no prueba");
    await research.getByText("Referencias contrastadas por campo", { exact: true }).click();
    await expect(research).toContainText("utm_source=openai");
  }
  await expect(research).toContainText("2000 tokens de entrada");
  await expect(research.getByRole("link")).toHaveCount(mode === "native" ? 1 : 12);
  const description = card.getByRole("textbox", { name: `Descripción ${id}`, exact: true });
  await expect(description).toHaveValue(/Semillas de ensayo/);
  if (mode === "source-reference") {
    await expect(description).not.toHaveValue(/articulaciones|maní|60%/);
    await expect(description).toHaveValue(/Envase individual identificado/);
    const diagnostics = flow.getByTestId("research-diagnostics");
    await expect(diagnostics.locator(":scope > summary")).toContainText("12 referencias web informadas");
    await expect(diagnostics.locator(":scope > summary")).toContainText("campos comerciales recuperados");
  }
  const detailBeforeReplay = await (await page.request.get(`/api/ecomm-app/workspace/commercial-flow/${job.id}`, {headers:{"X-Kiki-UI":"v2"}})).json();
  if(detailBeforeReplay.items[0].automation.openai_cache_reused){
    await expect(research.getByRole("button",{name:"Revalidar respuesta guardada · sin nueva consulta paga"})).toHaveCount(0);
  }else{
    const revalidated = page.waitForResponse(r => r.url().includes(`/research-revalidate/${id}`) && r.request().method() === "POST");
    await research.getByRole("button", { name: "Revalidar respuesta guardada · sin nueva consulta paga" }).click();
    expect((await revalidated).status()).toBe(200);
    await expect(research).toContainText("Respuesta guardada revalidada sin otra consulta paga");
    await expect(research).toContainText("PRUEBA SINTÉTICA");
    await expect(research.getByTestId("automatic-editorial")).toContainText("Redacción guardada revalidada");
  }
  await expect(card.getByRole("button", { name: "Aprobar ficha", exact: true })).toBeEnabled();
  await expect(page.locator("body")).toHaveJSProperty("scrollWidth", await page.evaluate(() => document.body.clientWidth));
  const gridBox = await flow.locator(".commercial-card-grid").boundingBox();
  const cardBox = await card.boundingBox();
  expect(cardBox!.width).toBeGreaterThan(gridBox!.width * .95);
  await expect(description).toHaveAttribute("rows", "7");
  await card.screenshot({ path: mode === "native" ? `artifacts/openai-research-${info.project.name}.png` : `artifacts/commercial-quality-${info.project.name}.png` });
  await card.getByRole("button", { name: "Aprobar ficha", exact: true }).click();
  await expect(card).toContainText(/Aprobada y guardada|Revisada · se conservaron los valores/);
  const saved = await (await page.request.get(`/api/ecomm-app/workspace/${id}`, { headers: { "X-Kiki-UI": "v2" } })).json();
  expect(saved.fields.description).toContain("Semillas de ensayo");
  expect(saved.fields.description).not.toMatch(/nutrir|articulaciones|salud de/);
  expect(saved.fields.sources.some((s: { url: string; verified: boolean }) => s.url.includes("manufacturer.example.org") && !s.verified)).toBe(true);
  const after = await (await page.request.get(`/api/ecomm-app/workspace/${id}/evidence`, { headers: { "X-Kiki-UI": "v2" } })).json();
  expect(after.documents.length).toBe(before.documents.length);
  const detail = await (await page.request.get(`/api/ecomm-app/workspace/commercial-flow/${job.id}`, { headers: { "X-Kiki-UI": "v2" } })).json();
  const diagnostics = detail.research_diagnostics.items[0];
  expect(diagnostics.commercial_fields_recovered).toBe(diagnostics.cited_web_fields.length);
  expect(Object.keys(diagnostics.commercial_values).sort()).toEqual([...diagnostics.cited_web_fields].sort());
  expect(JSON.stringify(diagnostics.commercial_values)).not.toContain("60%");
  if (mode === "source-reference") expect(diagnostics.held_claims.some((c: {text: string}) => c.text.includes("60%"))).toBe(true);
  expect(detail.coverage.documents_recorded).toBe(0);
  expect(detail.items[0].automation.search_requests).toBe(0);
  expect(detail.items[0].automation.openai_research.original_archived).toBe(false);
  await page.reload();
  const reopened = await (await page.request.get(`/api/ecomm-app/workspace/${id}`, { headers: { "X-Kiki-UI": "v2" } })).json();
  expect(reopened.version).toBe(saved.version);
  expect(reopened.fields.description).toBe(saved.fields.description);
});

}
