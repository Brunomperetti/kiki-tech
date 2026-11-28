import { test, expect } from "@playwright/test";
import { conflictingFieldKeys, fieldKeys, textFields } from "../src/integration/workspace-adapter";
import type { EcommEditableFields } from "../src/types/ecomm-app";

const blank = (): EcommEditableFields => ({
  ...Object.fromEntries(textFields.map(key => [key, ""])), attributes: [], media: [], sources: [],
}) as EcommEditableFields;

test("conflict table includes independent local and remote Tiendanube edits without changing editorial coverage", () => {
  const base = { ...blank(), tiendanube: { price: "100", stock: "5" } };
  const local = { ...base, tiendanube: { price: "120", stock: "5" } };
  const remote = { ...base, tiendanube: { price: "100", stock: "8" } };
  expect(conflictingFieldKeys(base, local, remote)).toEqual(["tiendanube"]);
  expect(conflictingFieldKeys(base, base, remote)).toEqual(["tiendanube"]);
  expect(conflictingFieldKeys(base, local, base)).toEqual(["tiendanube"]);
  expect(conflictingFieldKeys(base, base, base)).toEqual([]);
  expect(fieldKeys).toHaveLength(18);
  expect(fieldKeys).not.toContain("tiendanube");
  expect(base.tiendanube).toEqual({ price: "100", stock: "5" });
});

test("conflict table detects channel metadata additions/removal together with ordinary fields", () => {
  const base = blank();
  const remote = { ...base, title: "Ficha nueva", tiendanube: { weight: "0.500" } };
  expect(conflictingFieldKeys(base, base, remote)).toEqual(["title", "tiendanube"]);
  expect(conflictingFieldKeys(remote, { ...remote, tiendanube: {} }, remote)).toEqual(["tiendanube"]);
});
