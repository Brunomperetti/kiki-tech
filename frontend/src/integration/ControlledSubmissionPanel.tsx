import { useEffect, useRef, useState } from "react";
import { request } from "./catalog-adapter";
import { canWrite, production } from "./runtime";
import "./tiendanube-forms.css";

type Submission = {
  id: number; ecomm_id: string; state: string; revision: number; result_state?: string;
  operation: "CREATE_HIDDEN" | "UPDATE_CONTENT";
  preview_fingerprint: string; blockers: string[];
  target_product_id?: string; target_variant_id?: string;
  payload_preview: Record<string, unknown>;
  error_code?: string; provider_calls: number;
  product_admin_url?: string; optional_fields_notice?: string;
  field_plan?: { product: Record<string, unknown>; variant: Record<string, unknown>; images: Record<string, unknown>[]; visibility?: string; missing_optional: string[]; authority: Record<string, string>; references: { categories: { id: number; name: string }[]; locations: { id: string; name: string }[] } };
  pending_operations?: { operation: string; fields: string[] }[];
  steps?: { kind: string; state: string; remote_id?: string }[];
  history: { action: string; at: string }[];
};
const base = "/api/ecomm-app/workspace/channels/tn/submissions";
const stateLabels: Record<string, string> = {
  PARTIAL: "Envío parcial: revisá los pasos completados y los pendientes",
  FAILED: "Tiendanube rechazó el envío; revisá el motivo antes de preparar otro",
  PREVIEW: "Pendiente de confirmación", BLOCKED: "Requiere revisión",
  RUNNING: "Envío iniciado; consultar antes de repetir", UNKNOWN: "Resultado incierto; revisar en Tiendanube",
  SUCCEEDED: "Enviado; sin verificación registrada", SUCCEEDED_VERIFIED: "Contenido verificado; producto oculto", PENDING_VERIFICATION: "Lectura posterior pendiente; no repetir escritura", MISMATCH: "El contenido remoto difiere; revisar sin reenviar",
};
const errorLabels: Record<string, string> = {
  REMOTE_DUPLICATE_OR_INCOMPLETE_IDENTITY: "Se encontró un posible duplicado o un registro sin identidad suficiente. No se creó ningún producto.",
  REMOTE_PREFLIGHT_FAILED: "No se pudo completar la comprobación de duplicados. No se envió el producto.",
  LOCAL_EVIDENCE_CHANGED: "La ficha cambió durante la revisión. Volvé a previsualizar antes de enviar.",
  LOCAL_CAPTURE_CHANGED: "La captura del canal cambió. Revisá nuevamente antes de enviar.",
  PROVIDER_OUTCOME_UNKNOWN: "No se pudo confirmar la respuesta. Revisá la tienda antes de repetir: el producto podría haberse creado.",
  PROVIDER_HTTP_401: "Tiendanube rechazó la autorización. Pedí al administrador revisar la conexión; no se renuevan credenciales automáticamente.",
  PROVIDER_HTTP_403: "La aplicación no tiene permiso para crear productos en esta tienda. El administrador debe verificar los alcances de autorización.",
  PROVIDER_HTTP_422: "Tiendanube rechazó los datos del producto. Revisá los campos y los requisitos de la tienda.",
  PROVIDER_HTTP_429: "Tiendanube limitó las solicitudes. No se reintentará automáticamente.",
};
const fieldLabels: Record<string, string> = { name: "Título", description: "Descripción", brand: "Marca", sku: "SKU", barcode: "EAN original", categories: "Categorías y subcategorías", tags: "Tags", seo_title: "Título SEO", seo_description: "Descripción SEO", images: "Imágenes autorizadas", video_url: "Video externo autorizado", price: "Precio autorizado", promotional_price: "Precio promocional autorizado", stock: "Stock autorizado", weight: "Peso", width: "Ancho", height: "Alto", depth: "Profundidad" };
const defaultFields = ["name", "description", "brand", "sku", "barcode", "seo_title", "seo_description", "categories", "tags", "weight", "width", "height", "depth"];
const labels = { brand: "Marca", name: "Nombre exacto", presentation: "Presentación", quantity: "Cantidad comercial", pack: "Unidad, pack o combo", barcode: "EAN/GTIN y sus límites" };

export function ControlledSubmissionPanel({ id, csrf, blocked }: { id: string; csrf: string; blocked: boolean }) {
  const [open, setOpen] = useState(false), [busy, setBusy] = useState(false);
  const [items, setItems] = useState<Submission[]>([]), [selected, setSelected] = useState<Submission>();
  const [enabled, setEnabled] = useState(false), [error, setError] = useState("");
  const [loaded, setLoaded] = useState(false);
  const [operation, setOperation] = useState<Submission["operation"]>("CREATE_HIDDEN");
  const [product, setProduct] = useState(""), [variant, setVariant] = useState("");
  const [links, setLinks] = useState<{ product_id: string; variant_id: string }[]>([]);
  const [chosenFields, setChosenFields] = useState<string[]>(defaultFields);
  const [checks, setChecks] = useState<string[]>([]);
  const generation = useRef(0);
  useEffect(() => {
    generation.current++;
    setOpen(false); setItems([]); setSelected(undefined); setEnabled(false); setError("");
    setLoaded(false); setLinks([]); setOperation("CREATE_HIDDEN"); setChosenFields(defaultFields);
    setChecks([]); setProduct(""); setVariant(""); setBusy(false);
    return () => { generation.current++; };
  }, [id]);
  async function json(path: string, body?: unknown) {
    const response = await request(path, body === undefined ? undefined : {
      method: "POST", headers: { "Content-Type": "application/json", "X-CSRF-Token": csrf }, body: JSON.stringify(body),
    });
    const value = await response.json();
    if (!response.ok) throw new Error(typeof value.detail === "string" ? value.detail : "No se pudo completar la operación. Conservá el registro y revisá su estado.");
    return value;
  }
  async function run(action: () => Promise<void>) {
    const epoch = generation.current;
    setBusy(true); setError("");
    try { await action(); } catch (e) { if (epoch === generation.current) setError((e as Error).message); } finally { if (epoch === generation.current) setBusy(false); }
  }
  async function load(initial = false) {
    const epoch = generation.current;
    const value = await json(base + "?ecomm_id=" + encodeURIComponent(id));
    if (epoch !== generation.current) return;
    if (!Array.isArray(value.items) || value.items.some((item: Submission) => item.ecomm_id !== id)) throw new Error("Registro de envío incompatible con esta variante.");
    const linked: { product_id: string; variant_id: string }[] = value.linked_products || [];
    if (!Array.isArray(linked) || linked.some(link => !/^[1-9][0-9]{0,19}$/.test(link.product_id) || !/^[1-9][0-9]{0,19}$/.test(link.variant_id))) throw new Error("Destinos registrados incompatibles.");
    setLinks(linked);
    setItems(value.items); setEnabled(value.external_writes_enabled === true);
    if (initial) {
      setOperation(linked.length ? "UPDATE_CONTENT" : "CREATE_HIDDEN");
      setProduct(linked.length === 1 ? linked[0].product_id : "");
      setVariant(linked.length === 1 ? linked[0].variant_id : "");
      setChosenFields(linked.length ? [] : defaultFields);
      setSelected(undefined); setChecks([]);
    }
    setLoaded(true);
  }
  async function prepare() {
    const epoch = generation.current;
    const value = await json(base + "/preview", {
      request_key: crypto.randomUUID(), ecomm_id: id, operation, identity_checks: checks,
      review_mode: "MANUAL", selected_fields: chosenFields,
      reason: "Revisé manualmente la identidad, los campos seleccionados y las autorizaciones de esta variante para el envío confirmado.",
      target_product_id: operation === "UPDATE_CONTENT" ? product : null,
      target_variant_id: operation === "UPDATE_CONTENT" ? variant : null,
    });
    if (epoch !== generation.current) return;
    if (value.ecomm_id !== id || !Array.isArray(value.blockers)) throw new Error("La identidad de la previsualización no coincide.");
    setSelected(value); await load();
  }
  async function send(item: Submission) {
    if (!loaded || !enabled || item.state !== "PREVIEW" || item.ecomm_id !== id || !canWrite() || (item.operation === "CREATE_HIDDEN" && links.length > 0)) return;
    if (!window.confirm(item.operation === "CREATE_HIDDEN" ? "¿Crear este único producto OCULTO en Tiendanube? Se enviarán únicamente los campos mostrados en la previsualización. Se comprobarán duplicados antes de escribir." : "¿Actualizar este producto Tiendanube existente con los campos seleccionados? Revisá expresamente precio, stock y visibilidad si los incluiste.")) return;
    const epoch = generation.current;
    // No retry: an uncertain response requires reading the durable ledger.
    const value = await json(base + "/" + item.id + "/send", {
      expected_revision: item.revision, expected_preview_fingerprint: item.preview_fingerprint, confirm: true,
    });
    if (epoch !== generation.current) return;
    if (value.ecomm_id !== id) throw new Error("Registro de otra variante rechazado.");
    setSelected(value); await load();
  }
  if (!production) return null;
  return <section className="r-notice tn-submission-form" aria-label="Envíos controlados a Tiendanube">
    <button type="button" aria-expanded={open} disabled={busy} onClick={() => { setOpen(!open); if (!open) { setLoaded(false); setSelected(undefined); setChecks([]); void run(() => load(true)); } }}>Cargar producto en Tiendanube</button>
    {open && <>
      <p>{enabled ? "Escritura habilitada por configuración; cada envío requiere confirmación." : "Escrituras deshabilitadas. La previsualización local no modifica la tienda."}</p>
      <p>Guardá primero los cambios en Ficha. La creación oculta sólo exige un nombre y un SKU único; no requiere IA, documentación ni completar los 18 campos. Revisá que el nombre incluya la presentación.</p>
      <p>Identidad Ecomm-App: <strong>{id}</strong>. Un envío incierto o interrumpido se reconcilia antes de repetirlo. Las creaciones permanecen ocultas. Cambiar la visibilidad exige selección explícita y datos comerciales autorizados.</p>
      {loaded && links.length > 0 && <p role="status"><strong>Producto vinculado:</strong> actualizá el destino registrado sin crear otro producto. Elegí únicamente los campos que querés modificar.</p>}
      {!loaded && <p role="status">Consultá los envíos y destinos antes de preparar una operación.</p>}
      <label>Operación <select aria-label="Operación" value={operation} disabled={busy || !loaded} onChange={e => { setOperation(e.target.value as Submission["operation"]); if (e.target.value === "CREATE_HIDDEN") setChosenFields(prev => [...new Set([...prev, "name", "sku"])].filter(k => k !== "visibility")); setProduct(links.length === 1 ? links[0].product_id : ""); setVariant(links.length === 1 ? links[0].variant_id : ""); setSelected(undefined); }}><option value="CREATE_HIDDEN" disabled={links.length > 0}>Crear producto oculto</option><option value="UPDATE_CONTENT">Actualizar contenido existente</option></select></label>
      {operation === "UPDATE_CONTENT" && <label>Producto creado previamente desde KIKI <select aria-label="Producto creado previamente desde KIKI" value={product} disabled={busy || !loaded} onChange={e => { const link = links.find(v => v.product_id === e.target.value); setProduct(link?.product_id || ""); setVariant(link?.variant_id || ""); setSelected(undefined); }}><option value="">Seleccionar destino registrado</option>{links.map(link => <option key={link.product_id} value={link.product_id}>Producto {link.product_id} · variante {link.variant_id}</option>)}</select></label>}
      {operation === "UPDATE_CONTENT" && <button type="button" disabled={busy || !loaded || chosenFields.length === 0} onClick={() => { setChosenFields([]); setSelected(undefined); }}>Limpiar selección de campos</button>}
      <fieldset className="tn-choice-grid" disabled={busy || !loaded}><legend>Campos que serán enviados</legend>{Object.entries(fieldLabels).map(([key, label]) => <label className="tn-check" key={key}><input type="checkbox" checked={chosenFields.includes(key)} disabled={operation === "CREATE_HIDDEN" && ["name", "sku", "visibility"].includes(key)} onChange={e => { setChosenFields(e.target.checked ? [...chosenFields, key] : chosenFields.filter(v => v !== key)); setSelected(undefined); }} />{label}</label>)}</fieldset>
      <fieldset className="tn-review" disabled={busy || !loaded}><legend>Revisión del producto</legend><label className="tn-check"><input type="checkbox" checked={checks.length === 6} onChange={e => { setChecks(e.target.checked ? Object.keys(labels) : []); setSelected(undefined); }} />Revisé nombre, marca, presentación, cantidad, unidad o pack y EAN de esta variante. Los datos guardados son correctos.</label></fieldset>
      <button type="button" disabled={busy || !loaded || blocked || !canWrite() || checks.length !== 6 || (operation === "CREATE_HIDDEN" && links.length > 0) || (operation === "UPDATE_CONTENT" && !product) || chosenFields.length === 0} onClick={() => void run(prepare)}>Previsualizar para Tiendanube</button>
      {selected?.ecomm_id === id && <><h4>Envío #{selected.id}: {stateLabels[selected.result_state || selected.state] || selected.result_state || selected.state}</h4><p>{selected.operation} · Producto TN {selected.target_product_id || "pendiente de creación"} · Variante TN {selected.target_variant_id || "pendiente"}</p><div aria-label="Vista previa del producto oculto"><h4>{(selected.payload_preview.name as { es?: string })?.es}</h4><p>{selected.operation === "CREATE_HIDDEN" ? "Creación oculta para revisar antes de publicar." : "Actualización del producto existente; se conservan los campos no seleccionados."}</p>{!selected.field_plan && <dl>{Object.entries(selected.payload_preview).filter(([key]) => !["name", "published", "visibility"].includes(key)).map(([key, value]) => <div key={key}><dt>{({ description: "Descripción", brand: "Marca", variants: "SKU y EAN", seo_title: "Título SEO", seo_description: "Descripción SEO" } as Record<string, string>)[key] || key}</dt><dd style={{ whiteSpace: "pre-wrap", overflowWrap: "anywhere" }}>{typeof value === "string" ? value : Array.isArray(value) ? value.map(v => `SKU: ${v.sku}${v.barcode ? ` · EAN: ${v.barcode}` : " · EAN no disponible"}`).join("\n") : (value as { es?: string })?.es}</dd></div>)}</dl>}<p>{selected.optional_fields_notice}</p></div>{selected.field_plan && <div aria-label="Detalle de campos seleccionados"><p>Se conservarán los campos no seleccionados. Los campos opcionales sin valor se omiten.</p>{Object.entries({ "Producto": selected.field_plan.product, "Variante, precios y stock": selected.field_plan.variant }).map(([group, value]) => <div key={group}><h4>{group}</h4><dl>{Object.entries(value).map(([key, val]) => <div key={key}><dt>{fieldLabels[key] || ({published: "Creación oculta", variants: "Identidad de la variante", inventory_levels: "Stock por depósito"} as Record<string, string>)[key] || key}</dt><dd style={{ whiteSpace: "pre-wrap", overflowWrap: "anywhere" }}>{key === "categories" ? (val as number[]).map(id => `${selected.field_plan!.references.categories.find(c => c.id === id)?.name || "Categoría"} (ID ${id})`).join(", ") || "Eliminar todas las categorías (confirmado)" : key === "published" ? "Sí; permanece oculto" : key === "inventory_levels" ? (val as {location_id: string; stock: number}[]).map(v => `${selected.field_plan!.references.locations.find(l => l.id === v.location_id)?.name || v.location_id}: ${v.stock}`).join(", ") : typeof val === "string" ? val : Array.isArray(val) ? val.map(v => `SKU ${v.sku}${v.barcode ? ` · EAN ${v.barcode}` : ""}`).join(", ") : (val as {es?: string})?.es}</dd></div>)}</dl></div>)}<p>Imágenes autorizadas para añadir: {selected.field_plan.images.length}</p><ul>{selected.field_plan.images.map((image, i) => <li key={i} style={{overflowWrap:"anywhere"}}>{String(image.src)}</li>)}</ul><p>Visibilidad: {selected.field_plan.visibility || (selected.operation === "CREATE_HIDDEN" ? "Oculto" : "Conservar actual")}</p>{Object.entries(selected.field_plan.authority).filter(([, v]) => v).map(([key, v]) => <p key={key}>{key === "price_authority" ? "Fuente autorizada de precios" : "Fuente autorizada de stock"}: {v}</p>)}{selected.field_plan.missing_optional.length > 0 && <p>Sin valor para enviar: {selected.field_plan.missing_optional.map(k => fieldLabels[k] || k).join(", ")}</p>}{selected.steps && <ul>{selected.steps.map((step, i) => <li key={i}>{({create:"Creación", product:"Producto", variant:"Variante", image:"Imagen", visibility:"Visibilidad"} as Record<string,string>)[step.kind] || step.kind}: {({SUCCEEDED:"Completado", FAILED:"Rechazado", UNKNOWN:"Resultado incierto", SENDING:"Enviado; sin resultado confirmado", SKIPPED_ALREADY_PRESENT:"Ya existe; conservado"} as Record<string,string>)[step.state] || step.state}{step.remote_id ? ` · ID ${step.remote_id}` : ""}</li>)}</ul>}{selected.state !== "PREVIEW" && !!selected.pending_operations?.length && <p>Operaciones pendientes o sin confirmar: {selected.pending_operations.map(p => `${p.operation}: ${p.fields.map(f => fieldLabels[f] || f).join(", ")}`).join("; ")}. No se repetirán automáticamente.</p>}</div>}{selected.blockers.length > 0 && <ul>{selected.blockers.map((b, i) => <li key={i}>{b}</li>)}</ul>}<button type="button" disabled={busy || !loaded || blocked || !canWrite() || !enabled || selected.state !== "PREVIEW" || (selected.operation === "CREATE_HIDDEN" && links.length > 0)} onClick={() => void run(() => send(selected))}>{selected.operation === "CREATE_HIDDEN" ? "Enviar a Tiendanube" : "Confirmar actualización de contenido"}</button></>}
      <button type="button" disabled={busy} onClick={() => void run(() => load(!loaded))}>Consultar resultado del envío</button>
      <ul>{items.map(item => <li key={item.id}><button type="button" onClick={() => setSelected(item)}>#{item.id} · {item.operation === "CREATE_HIDDEN" ? "Creación oculta" : "Actualización de contenido"} · {stateLabels[item.result_state || item.state] || item.result_state || item.state}</button>{item.target_product_id && <> · Producto TN {item.target_product_id}</>}{(item.state === "SUCCEEDED" || item.state === "PARTIAL") && item.product_admin_url && <> · <a href={item.product_admin_url} target="_blank" rel="noopener noreferrer">Revisar producto en Tiendanube</a></>}{item.error_code && <> · {errorLabels[item.error_code] || "Tiendanube no confirmó la operación. Consultá el estado antes de repetir."}</>}<details><summary>Historial del envío</summary><ul>{item.history.map((event, i) => <li key={i}>{event.at} · {event.action}</li>)}</ul></details></li>)}</ul>
    </>}
    {error && <p role="alert">{error}</p>}
  </section>;
}
