import { test, expect, type Page } from "@playwright/test";
test.skip(
  process.env.KIKI_ENRICHMENT_SCENARIO !== "offline-evidence-ai",
  "Solo PostgreSQL descartable y documentos sintéticos",
);
test.setTimeout(180000);
const root = "/api/ecomm-app/workspace/commercial-flow";
async function read(page: Page, path: string) {
  const r = await page.request.get(path, { headers: { "X-Kiki-UI": "v2" } });
  expect(r.status(), await r.text()).toBe(200);
  return r.json();
}
async function post(page: Page, path: string, data: unknown) {
  const session = await read(page, "/api/auth/me");
  const r = await page.request.post(path, {
    headers: { "X-Kiki-UI": "v2", "X-CSRF-Token": session.csrf_token },
    data,
  });
  expect(r.status(), await r.text()).toBe(200);
  return r.json();
}
test("contrastar originales, elegir datos y conservar la ficha desde los tres pasos", async ({
  page,
  context,
}, info) => {
  const id = info.project.name === "desktop" ? "9104019" : "9104020";
  await context.route("**/*", (r) => {
    if (new URL(r.request().url()).origin !== "https://127.0.0.1:8443")
      throw new Error("Conexión externa prohibida");
    return r.continue();
  });
  page.on("dialog", (d) => void d.accept());
  await page.goto("/v2/");
  await page.getByLabel("Usuario", { exact: true }).fill("operador-prueba");
  await page
    .getByLabel("Contraseña", { exact: true })
    .fill("solo-datos-sinteticos");
  await page.getByRole("button", { name: "Ingresar", exact: true }).click();
  await expect(page.locator("#integration-search")).toBeVisible();
  const workspace = `/api/ecomm-app/workspace/${id}`;
  const current = await read(page, workspace);
  const name = current.source.product_name;
  for (const [index, description] of [
    "Semillas de ensayo para acompañar ensaladas y sopas. Presentación de 250 g.",
    "Semillas de ensayo para cocinar platos y guarniciones. Presentación de 250 g.",
  ].entries()) {
    const evidence = await read(page, workspace + "/evidence");
    const html = `<html><main><h1>${name}</h1><div itemscope itemtype="https://schema.org/Product"><span itemprop="name">${name}</span><span itemprop="size">250 g</span><p itemprop="description">${description}</p><img itemprop="image" src="https://fabricante-stage4.invalid/recursos/${id}.png"/></div></main></html>`;
    await post(page, workspace + "/documents/import", {
      kind: "FILE",
      web_snapshot: true,
      expected_version: evidence.version,
      filename: `original-sintetico-${index}.html`,
      content_type: "text/html",
      content_base64: Buffer.from(html).toString("base64"),
      reference_url: `https://fabricante-stage4.invalid/productos/ensayo-${id}-${index}/`,
      provenance_note:
        "Documento sintético de prueba; no documentación ni autorización comercial del cliente.",
      declared_consulted_at: new Date().toISOString(),
      authorized_local_processing: true,
    });
  }
  // Two source references have no document bytes and cannot inflate recovery.
  const domains = [`pending-${info.project.name}.example.org`, `specialist-${info.project.name}.example.org`];
  for (const domain of domains) {
    const evidence = await read(page, workspace + "/evidence");
    await post(page, workspace + "/documents/import", { kind: "URL", expected_version: evidence.version,
      reference_url: `https://${domain}/products/mix-${id}`, provenance_note: "SYNTHETIC reference for access policy review, without downloaded bytes.", authorized_local_processing: true });
  }
  await page.locator("#integration-search").fill(id);
  await page.getByRole("button", { name: "Buscar", exact: true }).click();
  await page.locator(`[data-ecomm-id="${id}"]`).getByRole("checkbox").check();
  const flow = page.getByTestId("commercial-three-step");
  // Exercise the preserved documentary mode explicitly; it is never an OpenAI fallback.
  await flow.getByText("Opciones de investigación y consumo", {exact:true}).click();
  await flow.getByLabel("Proveedor de investigación").selectOption("TAVILY");
  await flow
    .getByRole("button", { name: "Completar productos", exact: true })
    .click();
  const started = page.waitForResponse(
    (r) => r.url().endsWith(root) && r.request().method() === "POST",
  );
  await flow.getByRole("button", { name: "Confirmar y completar" }).click();
  const job = await (await started).json();
  const card = flow.getByTestId(`simple-card-${id}`);
  await expect(
    card.getByRole("button", { name: "Aprobar ficha", exact: true }),
  ).toBeEnabled({ timeout: 120000 });
  const diagnostics = flow.getByTestId("research-diagnostics");
  await diagnostics.locator("summary").click();
  const reported = (await read(page, `${root}/${job.id}`)).research_diagnostics;
  expect(reported.totals.documents_recovered).toBe(3);
  expect(reported.items[0].state).toBe("CONTRADICTORY");
  const downloading = page.waitForEvent("download");
  await diagnostics.getByRole("button", { name: "Exportar diagnóstico de investigación" }).click();
  const download = await downloading;
  expect(download.suggestedFilename()).toBe("kiki-investigacion-diagnostico.json");
  const tools = flow.getByTestId("source-batch-access");
  await tools.locator("summary").click();
  for (const domain of domains) {
    await tools.getByRole("checkbox", { name: domain, exact: true }).check();
    await tools.getByLabel(`Condiciones revisadas · ${domain}`, { exact: true }).fill(`https://${domain}/terms/`);
    await tools.getByLabel(`Revisión de acceso · ${domain}`, { exact: true }).fill("SYNTHETIC operator attestation of public access only; no facts or images approved.");
  }
  await tools.getByRole("checkbox", { name: "Revisé las condiciones de cada dominio seleccionado. Autorizo sólo lectura pública." }).check();
  await tools.screenshot({ path: `artifacts/intelligence-policies-${info.project.name}.png` });
  const approving = page.waitForResponse(r => r.url().endsWith("/source-access/batch") && r.request().method() === "POST");
  await tools.getByRole("button", { name: "Autorizar 2 dominios y continuar", exact: true }).click();
  const policyResponse = await approving;
  expect(policyResponse.status(), await policyResponse.text()).toBe(200);
  const policies = await policyResponse.json();
  expect(policies.policies).toHaveLength(2);
  expect(policies.network_requests).toBe(0);
  expect(policies.facts_approved).toBe(0);
  expect(policies.media_rights_granted).toBe(false);
  await tools.getByRole("button", { name: "Consultar inventario de fuentes" }).click();
  await expect(tools.getByLabel("Inventario de fuentes")).toContainText(domains[0]);
  await diagnostics.screenshot({ path: `artifacts/intelligence-research-${info.project.name}.png` });
  const alternatives = card.getByText(
    "Resolver datos diferentes desde esta ficha",
    { exact: true },
  );
  await alternatives.click();
  await expect(
    card.getByRole("button", { name: "Usar estos datos para revisar" }),
  ).toHaveCount(2);
  await card.screenshot({
    path: `artifacts/universal-sources-${info.project.name}.png`,
  });
  await card
    .getByRole("button", { name: "Usar estos datos para revisar" })
    .first()
    .click();
  await card
    .getByRole("button", { name: /^Aprobar (ficha|cambios)$/, exact: true })
    .click();
  await expect(card).toContainText("Aprobada y guardada");
  const saved = await read(page, workspace);
  expect(saved.fields.description).toContain("Semillas de ensayo para");
  const evidence = await read(page, workspace + "/evidence");
  expect(
    evidence.facts.some(
      (f: { state: string; field: string }) =>
        f.state === "REJECTED" && f.field === "product_description",
    ),
  ).toBe(true);
  expect(
    evidence.facts.some(
      (f: { state: string; field: string }) =>
        f.state === "APPROVED" && f.field === "product_description",
    ),
  ).toBe(true);
  const stale = await page.request.post(`${root}/${job.id}/cards/approve`, {
    headers: { "X-Kiki-UI": "v2" },
    data: { confirm: true, items: [] },
  });
  expect(stale.status()).toBe(403);
  await page.reload();
  const reopened = await read(page, workspace);
  expect(reopened.version).toBe(saved.version);
  expect(reopened.fields.description).toBe(saved.fields.description);
});
