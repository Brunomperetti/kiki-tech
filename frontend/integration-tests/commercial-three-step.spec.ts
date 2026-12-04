import { test, expect, type Page } from "@playwright/test";
test.skip(
  process.env.KIKI_STAGE4_SCENARIO !== "synthetic-commercial",
  "Solo PostgreSQL descartable y proveedores simulados",
);
test.setTimeout(180000);
const root = "/api/ecomm-app/workspace/commercial-flow";
async function read(page: Page, path: string) {
  const response = await page.request.get(path, {
    headers: { "X-Kiki-UI": "v2" },
  });
  expect(response.status(), await response.text()).toBe(200);
  return response.json();
}
test("tres pasos: completar, aprobar ficha parcial y crear/actualizar oculto desde la misma pantalla", async ({
  page,
  context,
}, info) => {
  const id = info.project.name === "desktop" ? "900006" : "900003";
  await context.route("**/*", (route) => {
    const url = new URL(route.request().url());
    if (url.origin !== "https://127.0.0.1:8443")
      throw new Error("Conexión externa no autorizada");
    if (
      /generate-ai$|\/sync$|\/auth-url$|\/manual\/start$|\/import-csv$/.test(
        url.pathname,
      )
    )
      throw new Error("Operación no autorizada");
    return route.continue();
  });
  page.on("dialog", (dialog) => void dialog.accept());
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
  await expect(page.locator(".commercial-advanced")).not.toHaveAttribute(
    "open",
    "",
  );
  await flow
    .getByRole("button", { name: "Completar productos", exact: true })
    .click();
  const started = page.waitForResponse(
    (r) => r.url().endsWith(root) && r.request().method() === "POST",
  );
  await flow.getByRole("button", { name: "Confirmar y completar" }).click();
  const start = await started;
  expect(start.status(), await start.text()).toBe(200);
  const job = await start.json();
  const card = flow.getByTestId(`simple-card-${id}`);
  await expect(
    card.getByRole("button", { name: "Aprobar ficha", exact: true }),
  ).toBeEnabled({ timeout: 120000 });
  await expect(
    card.getByRole("textbox", { name: `Título ${id}`, exact: true }),
  ).not.toHaveValue("");
  const evidence = await read(page, `/api/ecomm-app/workspace/${id}/evidence`);
  expect(
    evidence.facts.every((f: { state: string }) => f.state === "PENDING"),
  ).toBe(true);
  await expect(card).toContainText("datos pendientes");
  // One human action reviews visible facts/sources and saves the real editor.
  const approved = page.waitForResponse(
    (r) =>
      r.url().endsWith("/cards/approve") && r.request().method() === "POST",
  );
  await card
    .getByRole("button", { name: "Aprobar ficha", exact: true })
    .click();
  const response = await approved;
  expect(response.status(), await response.text()).toBe(200);
  expect((await response.json()).items[0].state).toBe("SAVED_DRAFT");
  await expect(card).toContainText("Aprobada y guardada");
  await card.getByRole("button", { name: "Editar ficha", exact: true }).click();
  const description = card.getByRole("textbox", {
    name: `Descripción ${id}`,
    exact: true,
  });
  const shorter = (await description.inputValue()).split("\n")[0];
  await description.fill(shorter);
  const edited = page.waitForResponse(
    (r) =>
      r.url().endsWith("/cards/approve") && r.request().method() === "POST",
  );
  await card
    .getByRole("button", { name: "Aprobar cambios", exact: true })
    .click();
  expect((await (await edited).json()).items[0].state).toBe("SAVED_DRAFT");
  await expect(card).toContainText("Aprobada y guardada");
  const saved = await read(page, `/api/ecomm-app/workspace/${id}`);
  expect(saved.fields.title).toBeTruthy();
  await flow.screenshot({
    path: `artifacts/commercial-three-step-${info.project.name}.png`,
  });
  // Reload automatically recovers the persistent commercial job and approved card.
  await page.reload();
  await expect(page.getByTestId(`simple-card-${id}`)).toContainText(
    "Aprobada y guardada",
  );
  await flow
    .getByRole("button", { name: "Enviar a Tiendanube", exact: true })
    .click();
  await expect(flow).toContainText("Crear producto oculto");
  await flow
    .getByRole("button", { name: "Confirmar envío de 1 fichas" })
    .click();
  await expect(flow).toContainText("Enviado y verificado · oculto · Comprobante", {
    timeout: 120000,
  });
  const review = await read(page, `${root}/${job.id}/review`);
  const receipt = review.items[0].submissions[0];
  expect(receipt.state).toBe("SUCCEEDED");
  expect(receipt.payload_preview.visibility).toBe("hidden");
  expect(receipt.field_plan.variant).not.toHaveProperty("price");
  expect(receipt.field_plan.variant).not.toHaveProperty("stock");
  // Same exact identity now updates its linked product, never creates another.
  await flow
    .getByRole("button", { name: "Enviar a Tiendanube", exact: true })
    .click();
  await expect(flow).toContainText(
    `Actualizar producto oculto ${receipt.target_product_id}`,
  );
  await flow
    .getByRole("button", { name: "Confirmar envío de 1 fichas" })
    .click();
  await expect
    .poll(async () => {
      const current = await read(page, `${root}/${job.id}/review`);
      return current.items[0].submissions[0].state;
    })
    .toBe("SUCCEEDED");
  await flow.screenshot({
    path: `artifacts/commercial-three-step-send-${info.project.name}.png`,
  });
  await expect(page).toHaveURL(/\/v2\//);
  await expect(page.locator(".commercial-advanced")).not.toHaveAttribute(
    "open",
    "",
  );
  expect((await read(page, `/api/ecomm-app/workspace/${id}`)).fields).toEqual(
    saved.fields,
  );
});

test("@batch20 20 productos: completar y aprobar juntos sin procedimientos técnicos", async ({
  page,
  context,
}, info) => {
  await context.route("**/*", (route) => {
    if (new URL(route.request().url()).origin !== "https://127.0.0.1:8443")
      throw new Error("Recurso externo bloqueado");
    return route.continue();
  });
  page.on("dialog", (dialog) => void dialog.accept());
  await page.goto("/v2/");
  await page.getByLabel("Usuario", { exact: true }).fill("operador-prueba");
  await page
    .getByLabel("Contraseña", { exact: true })
    .fill("solo-datos-sinteticos");
  await page.getByRole("button", { name: "Ingresar", exact: true }).click();
  await page.locator("#integration-search").fill("Semillas sintéticas E4");
  await page.getByRole("button", { name: "Buscar", exact: true }).click();
  await page
    .getByLabel("Variantes por página", { exact: true })
    .selectOption("25");
  await expect(page.locator("[data-ecomm-id]")).toHaveCount(20);
  await page
    .getByRole("button", {
      name: "Seleccionar hasta 20 productos de esta página",
      exact: true,
    })
    .click();
  const flow = page.getByTestId("commercial-three-step");
  // Exercise the preserved documentary mode explicitly; it is never an OpenAI fallback.
  await flow.getByText("Opciones de investigación y consumo", {exact:true}).click();
  await flow.getByLabel("Proveedor de investigación").selectOption("TAVILY");
  await flow
    .getByRole("button", { name: "Completar productos", exact: true })
    .click();
  await flow.getByRole("button", { name: "Confirmar y completar" }).click();
  const approveAll = flow.getByRole("button", {
    name: "Aprobar 20 fichas",
    exact: true,
  });
  await expect(approveAll).toBeEnabled({ timeout: 120000 });
  const response = page.waitForResponse(
    (r) =>
      r.url().endsWith("/cards/approve") && r.request().method() === "POST",
  );
  await approveAll.click();
  const result = await (await response).json();
  expect(result.items).toHaveLength(20);
  expect(
    result.items.every((r: { state: string }) => r.state === "SAVED_DRAFT"),
  ).toBe(true);
  await expect(
    flow.getByRole("button", { name: /Aprobada y guardada|Revisada · se conservaron los valores/, exact: true }),
  ).toHaveCount(20);
  await expect(
    flow.getByRole("button", { name: "Enviar a Tiendanube", exact: true }),
  ).toBeEnabled();
  // Individual approval must not discard edits on other cards.
  const firstCard = flow.locator(".commercial-card").nth(0);
  const secondCard = flow.locator(".commercial-card").nth(1);
  await firstCard.getByRole("button", { name: "Editar ficha", exact: true }).click();
  await secondCard.getByRole("button", { name: "Editar ficha", exact: true }).click();
  const secondDescription = secondCard.getByRole("textbox", { name: /^Descripción [0-9]+$/ });
  const previousDescription = await secondDescription.inputValue();
  // Viewport projects share the disposable editor; always change the input.
  const secondEdit = previousDescription.includes("\n")
    ? previousDescription.split("\n")[0]
    : previousDescription + "\n";
  await secondDescription.fill(secondEdit);
  await firstCard.getByRole("button", { name: "Aprobar cambios", exact: true }).click();
  await expect(firstCard.getByRole("button", { name: /Aprobada y guardada|Revisada · se conservaron los valores/, exact: true })).toBeVisible();
  await expect(secondDescription).toBeEditable();
  await expect(secondDescription).toHaveValue(secondEdit);
  await expect(flow.getByRole("button", { name: "Enviar a Tiendanube", exact: true })).toBeDisabled();
  await secondCard.getByRole("button", { name: "Aprobar cambios", exact: true }).click();
  await expect(flow.getByRole("button", { name: "Enviar a Tiendanube", exact: true })).toBeEnabled();
  await flow.evaluate((node) => node.scrollIntoView({ block: "start" }));
  await page.screenshot({
    path: `artifacts/commercial-three-step-batch-${info.project.name}.png`,
  });
  await expect(page.locator(".commercial-advanced")).not.toHaveAttribute(
    "open",
    "",
  );
});
