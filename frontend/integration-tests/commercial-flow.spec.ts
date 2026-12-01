import { test, expect, type Page } from "@playwright/test";
test.skip(
  process.env.KIKI_STAGE4_SCENARIO !== "synthetic-commercial",
  "Solo PG18 y proveedores sintéticos aislados",
);
test.setTimeout(180000);
test.use({ actionTimeout: 20000 });
const root = "/api/ecomm-app/workspace/commercial-flow";
const workspace = (id: string) => `/api/ecomm-app/workspace/${id}`;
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
async function select(page: Page, id: string) {
  await page.locator("#integration-search").fill(id);
  await page.getByRole("button", { name: "Buscar", exact: true }).click();
  await page.locator(`[data-ecomm-id="${id}"]`).getByRole("checkbox").check();
}
async function start(page: Page) {
  const panel = page.getByTestId("commercial-flow");
  await panel
    .getByRole("button", { name: "Generar fichas", exact: true })
    .click();
  await panel
    .getByRole("checkbox", { name: /Autorizo investigar estas/ })
    .check();
  const pending = page.waitForResponse(
    (r) => r.url().endsWith(root) && r.request().method() === "POST",
  );
  await panel
    .getByRole("button", { name: "Confirmar generación del lote", exact: true })
    .click();
  const response = await pending;
  expect(response.status(), await response.text()).toBe(200);
  const job = await response.json();
  await expect
    .poll(
      async () => {
        const result = await read(page, `${root}/${job.id}`);
        return result.items.filter((r: { state: string }) =>
          ["PENDING", "RUNNING"].includes(r.state),
        ).length;
      },
      { timeout: 120000 },
    )
    .toBe(0);
  await expect(
    panel.getByRole("button", {
      name: "Revisar resultados del lote",
      exact: true,
    }),
  ).toBeEnabled();
  return { panel, job };
}
test.beforeEach(async ({ page, context }) => {
  await context.route("**/*", (route) => {
    const url = new URL(route.request().url());
    if (url.origin !== "https://127.0.0.1:8443")
      throw new Error("Recurso externo no autorizado");
    if (
      /generate-ai$|\/sync$|\/auth-url$|\/manual\/start$|\/import-csv$/.test(
        url.pathname,
      )
    )
      throw new Error("Operación ajena al circuito autorizado");
    return route.continue();
  });
  page.on("dialog", (dialog) => void dialog.accept());
  await page.goto("/v2/");
  await page.getByLabel("Usuario", { exact: true }).fill("operador-prueba");
  await page
    .getByLabel("Contraseña", { exact: true })
    .fill("solo-datos-sinteticos");
  await page.getByRole("button", { name: "Ingresar", exact: true }).click();
  await expect(page.getByTestId("total").locator("strong")).toHaveText("30");
  await page.locator(".commercial-advanced > summary").click();
});
test("Mercedes: investigar, revisar hechos, generar propuesta, guardar y crear oculto sin cambiar de pantalla", async ({
  page,
}, info) => {
  const id = info.project.name === "desktop" ? "900004" : "900005";
  const initial = await read(page, workspace(id) + "/evidence");
  const registered = await post(page, workspace(id) + "/documents/import", {
    kind: "URL",
    expected_version: initial.version,
    reference_url: `https://fabricante-stage4.invalid/producto/${id}/`,
    provenance_note:
      "Referencia SINTÉTICA previamente registrada, sin bytes ni hechos del fabricante.",
    authorized_local_processing: true,
  });
  const referenceId = registered.incorporated_document_id;
  await select(page, id);
  await page
    .locator(`[data-ecomm-id="${id}"]`)
    .getByRole("button", { name: "Ver ficha", exact: true })
    .click();
  await page
    .getByRole("button", {
      name: "Generar ficha comercial de este producto",
      exact: true,
    })
    .click();
  await expect(page.getByTestId("commercial-flow")).toContainText(
    "Guía rápida para Mercedes",
  );
  const { panel, job } = await start(page);
  await panel
    .getByRole("button", { name: "Revisar resultados del lote", exact: true })
    .click();
  const article = panel.getByTestId(`commercial-flow-${id}`);
  await expect(article).toContainText("18 campos");
  const dossier = await read(page, `${root}/${job.id}/review`);
  const original = dossier.items[0];
  expect(original.documents.length).toBeGreaterThan(0);
  expect(
    original.documents.some(
      (d: {
        id: string;
        version: number;
        body: { original: { size: number } };
      }) => d.id === referenceId && d.version === 2 && d.body.original.size > 0,
    ),
  ).toBe(true);
  expect(dossier.job.search_requests).toBe(0);
  expect(
    original.facts.every((f: { state: string }) => f.state === "PENDING"),
  ).toBeTruthy();
  await panel
    .getByLabel("Motivo de la revisión de fuentes y hechos")
    .fill(
      "PRUEBA: revisé explícitamente el original, su identidad y cada cita del documento sintético.",
    );
  await article
    .locator("summary")
    .filter({ hasText: "Fuentes, hechos y citas para revisar" })
    .click();
  await article.getByRole("button", { name: /Confirmar procedencia/ }).click();
  const reviewed = await read(page, `${root}/${job.id}/review`);
  const row = reviewed.items[0];
  expect(row.documents[0].body.source.review_state).toBe("REVIEWED");
  // Opening a source does not approve its factual claims.
  expect(
    row.facts.every((f: { state: string }) => f.state !== "APPROVED"),
  ).toBeTruthy();
  await expect(
    article.getByRole("checkbox", { name: /product_name:/ }),
  ).toBeEnabled();
  const checkboxes = article.getByRole("checkbox");
  for (const box of await checkboxes.all()) {
    if (await box.isEnabled()) await box.check();
  }
  const factReview = page.waitForResponse(
    (r) => r.url().endsWith("/facts-review") && r.request().method() === "POST",
  );
  await panel
    .getByRole("button", {
      name: "Aprobar hechos seleccionados y preparar propuestas",
      exact: true,
    })
    .click();
  const factResponse = await factReview;
  expect(factResponse.status(), await factResponse.text()).toBe(200);
  const proposal = await read(page, workspace(id) + "/proposals");
  expect(proposal.available).toBe(true);
  expect(proposal.fields.title.evidence_ids.length).toBeGreaterThan(0);
  const bulk = panel.getByLabel("Revisión comercial por lotes", {
    exact: true,
  });
  await bulk.locator("summary").first().click();
  await bulk.getByRole("button", { name: /Comparar propuestas de/ }).click();
  const compare = bulk.getByTestId(`commercial-review-${id}`);
  await compare.locator("summary").first().click();
  await compare
    .getByRole("button", {
      name: "Aceptar campos respaldados que revisé",
      exact: true,
    })
    .click();
  await bulk
    .getByRole("checkbox", { name: /Revisé los valores y sus citas/ })
    .check();
  await bulk
    .getByRole("button", {
      name: "Guardar selección revisada como borrador",
      exact: true,
    })
    .click();
  await expect(bulk).toContainText("1 borradores guardados");
  const saved = await read(page, workspace(id));
  expect(saved.version).toBeGreaterThan(0);
  expect(saved.fields.title).toBeTruthy();
  expect(saved.history.length).toBeGreaterThan(0);
  await panel
    .getByRole("button", { name: "Revisar resultados del lote", exact: true })
    .click();
  await article
    .getByRole("checkbox", { name: /Incluir esta variante/ })
    .check();
  const send = panel
    .locator("details")
    .filter({
      has: page.locator("summary", { hasText: "Enviar a Tiendanube" }),
    })
    .last();
  await send.locator("summary").first().click();
  for (const checkbox of await send
    .locator("fieldset")
    .getByRole("checkbox")
    .all())
    await checkbox.uncheck();
  await send.getByRole("checkbox", { name: "Título", exact: true }).check();
  await send
    .getByRole("checkbox", { name: "Descripción", exact: true })
    .check();
  await send
    .getByRole("button", {
      name: "Previsualizar destinos y modificaciones del lote",
      exact: true,
    })
    .click();
  await expect(send).toContainText("Crear oculto");
  const response = page.waitForResponse(
    (r) =>
      r.url().endsWith(`/sends/confirm`) && r.request().method() === "POST",
  );
  await send
    .getByRole("button", {
      name: "Confirmar envío del lote a Tiendanube",
      exact: true,
    })
    .click();
  expect((await response).status()).toBe(200);
  await expect(panel).toContainText("Envío confirmado");
  const receipts = await read(
    page,
    "/api/ecomm-app/workspace/channels/tn/submissions?ecomm_id=" + id,
  );
  const list = receipts.items || receipts;
  const last = list.find(
    (r: { ecomm_id: string; state: string }) =>
      r.ecomm_id === id && r.state === "SUCCEEDED",
  );
  expect(last).toBeTruthy();
  expect(last.payload_preview.visibility).toBe("hidden");
  await expect(
    panel.getByRole("button", {
      name: "Revisar resultados del lote",
      exact: true,
    }),
  ).toBeEnabled();
  await send.scrollIntoViewIfNeeded();
  await page.screenshot({
    path: `artifacts/commercial-optimization-send-${info.project.name}.png`,
    fullPage: false,
  });
  for (const section of [bulk, article.locator("details").first()]) {
    if ((await section.getAttribute("open")) !== null)
      await section.locator("summary").first().click();
  }
  await panel.evaluate((node) => node.scrollIntoView({ block: "start" }));
  await page.screenshot({
    path: `artifacts/commercial-optimization-${info.project.name}.png`,
    fullPage: false,
  });
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= window.innerWidth,
    ),
  ).toBe(true);
});
test("20 variantes: reutilización de documentos, cobertura, categorías, multimedia y revisión mensual", async ({
  page,
}, info) => {
  await page.locator("#integration-search").fill("Semillas sintéticas E4");
  await page.getByRole("button", { name: "Buscar", exact: true }).click();
  await page
    .getByLabel("Variantes por página", { exact: true })
    .selectOption("25");
  await expect(page.locator("[data-ecomm-id]")).toHaveCount(20);
  await page
    .getByRole("button", { name: "Seleccionar hasta 20 productos de esta página", exact: true })
    .click();
  const { panel, job } = await start(page);
  const result = await read(page, `${root}/${job.id}`);
  expect(result.total).toBe(20);
  expect(result.search_requests).toBe(0);
  expect(result.automatic_fact_approvals).toBe(0);
  const report = await read(page, `${root}/${job.id}/review`);
  expect(report.items).toHaveLength(20);
  expect(
    report.items.every(
      (r: { coverage: { total_fields: number } }) =>
        r.coverage.total_fields === 18,
    ),
  ).toBe(true);
  await panel
    .getByRole("button", { name: "Revisar resultados del lote", exact: true })
    .click();
  await expect(
    panel.getByLabel("Revisión de productos del lote").locator("article"),
  ).toHaveCount(20);
  await panel
    .locator("summary")
    .filter({ hasText: "Revisión mensual del catálogo" })
    .click();
  await expect(panel).toContainText("mensual");
  await panel.evaluate((node) => node.scrollIntoView({ block: "start" }));
  await page.screenshot({
    path: `artifacts/commercial-optimization-batch-${info.project.name}.png`,
    fullPage: false,
  });
});
test("excepciones y pausa persistente: continuar otras variantes y proteger CSRF", async ({
  page,
}) => {
  const job = await post(page, root, {
    request_key: crypto.randomUUID(),
    ecomm_ids: ["9104091", "900006"],
    background: false,
    confirm: true,
  });
  let current = await post(page, `${root}/${job.id}/control/pause`, {
    expected_revision: job.revision,
    confirm: true,
  });
  const session = await read(page, "/api/auth/me");
  const stopped = await page.request.post(`${root}/${job.id}/control/step`, {
    headers: { "X-Kiki-UI": "v2", "X-CSRF-Token": session.csrf_token },
    data: { expected_revision: current.revision, confirm: true },
  });
  expect(stopped.status()).toBe(409);
  current = await post(page, `${root}/${job.id}/control/resume`, {
    expected_revision: current.revision,
    confirm: true,
  });
  for (let n = 0; n < 2; n++)
    current = await post(page, `${root}/${job.id}/control/step`, {
      expected_revision: current.revision,
      confirm: true,
    });
  expect(
    current.items.find((r: { ecomm_id: string }) => r.ecomm_id === "9104091")
      .state,
  ).toBe("BLOCKED");
  expect(
    current.items.find((r: { ecomm_id: string }) => r.ecomm_id === "900006")
      .state,
  ).toMatch(/IMPORTED|ALREADY_PRESENT/);
  const noCsrf = await page.request.post(root, {
    headers: { "X-Kiki-UI": "v2" },
    data: {
      request_key: crypto.randomUUID(),
      ecomm_ids: ["900006"],
      background: true,
      confirm: true,
    },
  });
  expect(noCsrf.status()).toBe(403);
});
