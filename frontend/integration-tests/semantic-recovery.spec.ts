import { test, expect } from "@playwright/test";
test.skip(
  process.env.KIKI_ENRICHMENT_SCENARIO !== "offline-evidence-ai",
  "PostgreSQL descartable y reproducción sintética",
);
test.setTimeout(180000);
test("recuperar H5 guardado, revisar identidad, miniaturas y aprobar desde la ficha", async ({
  page,
  context,
}, info) => {
  const id = info.project.name === "desktop" ? "9104017" : "9104018";
  await context.route("**/*", (r) => {
    if (new URL(r.request().url()).origin !== "https://127.0.0.1:8443")
      throw new Error("Conexión externa no autorizada");
    return r.continue();
  });
  page.on("dialog", (d) => void d.accept());
  await page.goto("/v2/");
  await page.getByLabel("Usuario", { exact: true }).fill("operador-prueba");
  await page
    .getByLabel("Contraseña", { exact: true })
    .fill("solo-datos-sinteticos");
  await page.getByRole("button", { name: "Ingresar", exact: true }).click();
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
  await flow.getByRole("button", { name: "Confirmar y completar" }).click();
  const card = flow.getByTestId(`simple-card-${id}`);
  await expect(
    card.getByRole("button", { name: "Aprobar ficha", exact: true }),
  ).toBeEnabled({ timeout: 120000 });
  const tools = card.getByTestId(`document-tools-${id}`);
  await tools.locator("summary").first().click();
  const doc = tools
    .locator(".commercial-document")
    .filter({ hasText: `legacy-h5-synthetic-${id}.html` });
  await expect(doc).toContainText("INSUFFICIENT_DATA");
  await doc
    .getByRole("button", { name: "Reprocesar original guardado", exact: true })
    .click();
  await expect(doc).toContainText("TEXT_EXTRACTED");
  await doc
    .getByText("Identidad y citas del original", { exact: true })
    .click();
  await expect(doc).toContainText("No figura en el documento");
  await expect(doc).toContainText("Ingredientes:");
  await doc.getByRole("checkbox").check();
  await doc
    .getByRole("button", {
      name: "Confirmar correspondencia documental",
      exact: true,
    })
    .click();
  await expect(doc).toContainText("REVIEWED");
  const resources = card.getByTestId(`resources-${id}`);
  await resources.locator("summary").first().click();
  await expect(
    resources.getByRole("button", { name: "Ver miniatura candidata" }),
  ).toHaveCount(4);
  await resources
    .getByRole("button", { name: "Ver miniatura candidata" })
    .first()
    .click();
  await expect(
    resources.locator(".commercial-identification img"),
  ).toBeVisible();
  await expect(
    resources.locator(".commercial-identification img"),
  ).toHaveJSProperty("naturalWidth", 320);
  await expect(
    resources.getByRole("button", { name: "Vista previa autorizada" }).first(),
  ).toBeDisabled();
  await expect(page.locator("body")).toHaveJSProperty(
    "scrollWidth",
    await page.evaluate(() => document.body.clientWidth),
  );
  await tools
    .getByLabel("URL del fabricante o fuente")
    .fill(`https://fabricante-candidato.invalid/producto/${id}/`);
  await tools
    .getByRole("button", { name: "Agregar referencia", exact: true })
    .click();
  const access = card.getByTestId(`source-access-${id}`);
  await access.locator("summary").first().click();
  await access
    .getByRole("button", { name: "Revisar acceso a la fuente", exact: true })
    .first()
    .click();
  const terms = access.getByLabel("Referencia de condiciones de acceso");
  const why = access.getByLabel("Resultado de la revisión");
  await terms.fill("https://fabricante-candidato.invalid/condiciones/");
  await why.fill(
    "Revisión SINTÉTICA de diseño: no se autoriza una fuente real ni se efectúan consultas.",
  );
  const a = await terms.boundingBox(),
    b = await why.boundingBox();
  expect(a && b && b.y > a.y + a.height).toBeTruthy();
  await card.screenshot({
    path: `artifacts/semantic-recovery-${info.project.name}.png`,
  });
  const options = card.getByText("Resolver datos diferentes desde esta ficha", {
    exact: true,
  });
  if (await options.isVisible()) {
    await options.click();
    const choice = card
      .locator("section")
      .filter({
        has: page.locator("b", { hasText: `legacy-h5-synthetic-${id}.html` }),
      })
      .filter({
        has: page.getByRole("button", {
          name: "Usar estos datos para revisar",
        }),
      })
      .last();
    await choice
      .getByRole("button", { name: "Usar estos datos para revisar" })
      .click();
  }
  await card
    .getByRole("button", { name: /^Aprobar (ficha|cambios)$/, exact: true })
    .click();
  await expect(card).toContainText("Aprobada y guardada");
  const result = await page.request.get(`/api/ecomm-app/workspace/${id}`, {
    headers: { "X-Kiki-UI": "v2" },
  });
  expect(result.status()).toBe(200);
  const saved = await result.json();
  expect(saved.fields.description).toContain("Semillas de ensayo");
  expect(saved.fields.media).toHaveLength(0);
  await page.reload();
  const recovered = await page.request.get(`/api/ecomm-app/workspace/${id}`, {
    headers: { "X-Kiki-UI": "v2" },
  });
  expect((await recovered.json()).fields.description).toBe(
    saved.fields.description,
  );
});
