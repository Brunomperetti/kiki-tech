import { test, expect } from "@playwright/test";
test.skip(
  process.env.KIKI_ENRICHMENT_SCENARIO !== "offline-evidence-ai",
  "PostgreSQL descartable y transporte IA sintético",
);
test.setTimeout(180000);
test("enriquecimiento respaldado y permisos dentro de los tres pasos", async ({
  page,
  context,
}, info) => {
  const id = info.project.name === "desktop" ? "9104001" : "9104002";
  await context.route("**/*", (route) => {
    const url = new URL(route.request().url());
    if (url.href === `https://fabricante-stage4.invalid/recursos/${id}.png`)
      return route.fulfill({
        contentType: "image/svg+xml",
        headers: { "Access-Control-Allow-Origin": "*" },
        body: '<svg xmlns="http://www.w3.org/2000/svg" width="420" height="180"><rect width="420" height="180" fill="#e9f1df"/><text x="20" y="90" fill="#264e43" font-size="18">Imagen SINTÉTICA autorizada · prueba</text></svg>',
      });
    if (url.origin !== "https://127.0.0.1:8443")
      throw new Error("Acceso externo no autorizado");
    if (/\/sync$|\/auth-url$|\/manual\/start$|\/import-csv$/.test(url.pathname))
      throw new Error("Operación productiva no autorizada");
    return route.continue();
  });
  page.on("dialog", (dialog) => void dialog.accept());
  await page.goto("/v2/");
  await page.getByLabel("Usuario", { exact: true }).fill("operador-prueba");
  await page
    .getByLabel("Contraseña", { exact: true })
    .fill("solo-datos-sinteticos");
  await page.getByRole("button", { name: "Ingresar", exact: true }).click();
  await expect(page.locator("#integration-search")).toBeVisible();
  if (info.project.name === "mobile") {
    const headers = { "X-Kiki-UI": "v2" };
    const session = await (
      await page.request.get("/api/auth/me", { headers })
    ).json();
    const base = `/api/ecomm-app/workspace/${id}`;
    const current = await (await page.request.get(base, { headers })).json();
    const evidence = await (
      await page.request.get(base + "/evidence", { headers })
    ).json();
    const name = current.source.product_name;
    const html = `<html><main><h1>${name}</h1><div itemscope itemtype="https://schema.org/Product"><span itemprop="name">${name}</span><span itemprop="size">250 g</span><img itemprop="image" src="https://fabricante-stage4.invalid/recursos/${id}.png"/></div></main></html>`;
    const original = await page.request.post(base + "/documents/import", {
      headers: { ...headers, "X-CSRF-Token": session.csrf_token },
      data: {
        kind: "FILE",
        expected_version: evidence.version,
        web_snapshot: true,
        filename: "recurso-sintetico.html",
        content_type: "text/html",
        content_base64: Buffer.from(html).toString("base64"),
        reference_url: `https://fabricante-stage4.invalid/producto/${id}/foto/`,
        provenance_note:
          "HTML sintético para comprobar extracción y permisos; no material auténtico del cliente.",
        declared_consulted_at: new Date().toISOString(),
        authorized_local_processing: true,
      },
    });
    expect(original.status(), await original.text()).toBe(200);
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
  await flow.getByRole("button", { name: "Confirmar y completar" }).click();
  const card = flow.getByTestId(`simple-card-${id}`);
  await expect(
    card.getByRole("button", { name: "Aprobar ficha", exact: true }),
  ).toBeEnabled({ timeout: 120000 });
  await card
    .getByRole("button", { name: "Aprobar ficha", exact: true })
    .click();
  await expect(card).toContainText(/Aprobada y guardada|Revisada · se conservaron los valores/);
  const resourcesPanel = card.getByTestId(`resources-${id}`);
  await resourcesPanel
    .getByText("Imágenes y videos · revisar recursos y permisos", {
      exact: true,
    })
    .click();
  if (info.project.name === "mobile") {
    await resourcesPanel
      .getByRole("button", { name: "Incorporar candidato", exact: true })
      .first()
      .click();
    await card
      .getByRole("button", { name: "Aprobar ficha", exact: true })
      .click();
    await expect(card).toContainText(/Aprobada y guardada|Revisada · se conservaron los valores/);
  }
  await expect(
    resourcesPanel
      .getByRole("button", { name: "Revisar autorización" })
      .first(),
  ).toBeVisible();
  const open = card.getByText("Mejorar redacción con IA", { exact: true });
  await open.click();
  await card
    .getByRole("button", { name: /Mejorar redacción/, exact: false })
    .click();
  await expect(
    card.getByRole("button", { name: /Usar propuesta de/ }),
  ).toBeVisible({ timeout: 30000 });
  await card.screenshot({
    path: `artifacts/commercial-enrichment-copy-${info.project.name}.png`,
  });
  await card.getByRole("button", { name: /Usar propuesta de/ }).click();
  await card
    .getByRole("button", { name: "Aprobar cambios", exact: true })
    .click();
  await expect(card).toContainText(/Aprobada y guardada|Revisada · se conservaron los valores/);
  await card.getByText(/^Respaldo y datos contradictorios/).click();
  await expect(card).toContainText("campos con contenido");
  // The panel remains open across editorial approval and reloads its registry.
  await expect(
    resourcesPanel
      .getByRole("button", { name: "Revisar autorización" })
      .first(),
  ).toBeVisible();
  await expect(card).toContainText("permisos");
  if (info.project.name === "desktop") {
    const resources = card.getByTestId(`resources-${id}`);
    await expect(
      resources.getByRole("button", { name: "Revisar autorización" }).first(),
    ).toBeVisible();
    await expect(
      resources
        .getByRole("button", { name: "Vista previa autorizada" })
        .first(),
    ).toBeDisabled();
    const response = await page.request.get(
      `/api/ecomm-app/workspace/commercial-flow/${(await (await page.request.get("/api/ecomm-app/workspace/commercial-flow")).json()).items[0].id}/resources/${id}`,
      { headers: { "X-Kiki-UI": "v2" } },
    );
    expect(response.status()).toBe(200);
    const registry = await response.json();
    const doc = registry.documents.find((d: { sections: { text: string }[] }) =>
      d.sections.some((s) =>
        s.text.includes(
          `uso comercial de https://fabricante-stage4.invalid/recursos/${id}.png`,
        ),
      ),
    );
    const section = doc.sections.find((s: { text: string }) =>
      s.text.includes(
        `uso comercial de https://fabricante-stage4.invalid/recursos/${id}.png`,
      ),
    );
    await resources
      .getByRole("button", { name: "Revisar autorización" })
      .first()
      .click();
    await resources
      .getByLabel("Documento de autorización")
      .selectOption(doc.id);
    await resources
      .getByLabel("Ubicación del permiso")
      .selectOption(section.location);
    await resources
      .getByLabel("Alcance y motivo")
      .fill(
        "Revisión SINTÉTICA del permiso comercial literal para esta presentación exacta.",
      );
    await resources.getByLabel("Vencimiento documentado").fill("2030-12-31");
    await resources
      .getByRole("button", {
        name: "Registrar autorización comercial",
        exact: true,
      })
      .click();
    await expect(
      resources
        .getByRole("button", { name: "Vista previa autorizada" })
        .first(),
    ).toBeEnabled();
    const opened = context.waitForEvent("page");
    await resources
      .getByRole("button", { name: "Vista previa autorizada" })
      .first()
      .click();
    const resourcePage = await opened;
    await expect(resourcePage.locator("svg")).toBeVisible();
    await resourcePage.screenshot({
      path: "artifacts/commercial-enrichment-resource-desktop.png",
    });
    await resourcePage.close();
    await card
      .getByRole("button", { name: "Aprobar ficha", exact: true })
      .click();
    await expect(card).toContainText(/Aprobada y guardada|Revisada · se conservaron los valores/);
  }
  await flow.screenshot({
    path: `artifacts/commercial-enrichment-${info.project.name}.png`,
  });
  await page.reload();
  await expect(page.getByTestId(`simple-card-${id}`)).toContainText(
    /Aprobada y guardada|Revisada · se conservaron los valores/,
  );
});
