import { useState } from "react";
import type { EcommEditableFields } from "../types/ecomm-app";
import { request } from "./catalog-adapter";
import { production } from "./runtime";
import "./tiendanube-forms.css";
type Options = { categories: { id: number; name: string; parent: number | null }[]; locations: { id: string; name: string }[]; captured_at: string; locations_error?: string };
export function TiendanubeProductFields({ fields, csrf, onChange }: { fields: EcommEditableFields; csrf: string; onChange: (value: Record<string, string>) => void }) {
  const [options, setOptions] = useState<Options>(), [busy, setBusy] = useState(false), [error, setError] = useState("");
  const values = fields.tiendanube || {};
  function set(key: string, value: string) {
    const next = { ...values };
    if (value) next[key] = value; else delete next[key];
    onChange(next);
  }
  async function load() {
    setBusy(true); setError("");
    try {
      const response = await request("/api/ecomm-app/workspace/channels/tn/submissions/options/refresh", { method: "POST", headers: { "X-CSRF-Token": csrf } });
      const body = await response.json();
      if (!response.ok) throw new Error(typeof body.detail === "string" ? body.detail : "No se pudieron consultar las opciones reales. No se modificó la tienda.");
      if (!Array.isArray(body.categories) || !Array.isArray(body.locations)) throw new Error("Opciones incompatibles");
      setOptions(body);
    } catch (e) { setError((e as Error).message); } finally { setBusy(false); }
  }
  if (!production) return null;
  const ids = (values.categories || "").split(",").filter(Boolean);
  const parent = ids[0] || "";
  return <details className="tn-commercial-form"><summary>Datos comerciales para Tiendanube</summary>
    <p>Se guardan con la misma ficha y su historial. Sólo se enviarán después de previsualizar, seleccionar los campos y confirmar. Los datos de Ecomm-App permanecen intactos.</p>
    <button type="button" disabled={busy} onClick={() => void load()}>Consultar categorías y depósitos reales de Tiendanube</button>
    {error && <p role="alert">{error}</p>}
    {options && <><p>Opciones consultadas: {options.captured_at}</p>
      <div className="tn-form-grid"><label>Categoría Tiendanube <select aria-label="Categoría Tiendanube" value={parent} onChange={e => set("categories", e.target.value)}><option value="">No enviar categoría</option>{options.categories.filter(c => c.parent === null).map(c => <option key={c.id} value={c.id}>{c.name}</option>)}</select></label>
      <label>Subcategoría Tiendanube <select aria-label="Subcategoría Tiendanube" value={ids[1] || ""} onChange={e => set("categories", [parent, e.target.value].filter(Boolean).join(","))}><option value="">Sin subcategoría</option>{options.categories.filter(c => String(c.parent) === parent).map(c => <option key={c.id} value={c.id}>{c.name}</option>)}</select></label>
      </div>{options.locations_error && <p role="status">{options.locations_error}</p>}
      <label>Depósito autorizado para stock <select aria-label="Depósito autorizado para stock" value={values.location_id || ""} onChange={e => set("location_id", e.target.value)}><option value="">Seleccionar si hay varios depósitos</option>{options.locations.map(c => <option key={c.id} value={c.id}>{c.name}</option>)}</select></label>
    </>}
    {values.categories && <p>IDs de categorías guardados: {values.categories}. Consultá opciones para ver sus nombres o cambiarlos.</p>}
    <label className="tn-check"><input type="checkbox" checked={values.clear_categories === "SI"} onChange={e => set("clear_categories", e.target.checked ? "SI" : "")} />Eliminar todas las categorías al actualizar (sólo si no hay categorías seleccionadas y autorizás ese campo)</label>
    <div className="tn-form-grid">{Object.entries({ price: "Precio de venta autorizado", promotional_price: "Precio promocional autorizado", price_authority: "Fuente y autorización de precios (quién los administra; mínimo 20 caracteres)", stock: "Stock autorizado (cantidad entera, sin stock infinito)", stock_authority: "Fuente y autorización del stock (quién lo administra; mínimo 20 caracteres)", weight: "Peso en kg", width: "Ancho en cm", height: "Alto en cm", depth: "Profundidad en cm", tags: "Tags Tiendanube separados por comas" }).map(([key, label]) => <label key={key} className={key.endsWith("authority") || key === "tags" ? "tn-wide" : undefined}>{label}<input aria-label={label} value={values[key] || ""} maxLength={key.endsWith("authority") ? 450 : key === "tags" ? 450 : 20} onChange={e => set(key, e.target.value)} /></label>)}
    </div><label>Visibilidad solicitada al actualizar <select aria-label="Visibilidad solicitada al actualizar" value={values.visibility || ""} onChange={e => set("visibility", e.target.value)}><option value="">Conservar visibilidad actual</option><option value="hidden">Oculto</option><option value="unlisted">No listado</option><option value="visible">Visible (exige precio y stock positivos autorizados en el envío)</option></select></label>
    <p>Las creaciones siempre permanecen ocultas. Fotos y video externo se toman de los recursos de esta ficha con permiso vigente. La presentación debe estar incluida en el título. El handle/URL y los videos nativos no se editan sin contrato acreditado.</p>
  </details>;
}
