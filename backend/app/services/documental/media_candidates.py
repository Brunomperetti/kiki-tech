"""Read bounded archived Product JSON-LD, never fetch or approve public media."""

import base64
import json
from html.parser import HTMLParser
from urllib.parse import urljoin
from .media_rights import safe_media_url, media_grant_current


class ProductResources(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.active = False
        self.text = ""
        self.products = []
        self.overflow = False

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if (
            tag == "script"
            and attrs.get("type", "").casefold() == "application/ld+json"
        ):
            self.active, self.text, self.overflow = True, "", False

    def handle_data(self, text):
        if self.active:
            if len(self.text) + len(text) > 512 * 1024:
                self.overflow = True
            elif not self.overflow:
                self.text += text

    def handle_endtag(self, tag):
        if tag != "script" or not self.active:
            return
        self.active = False
        if self.overflow:
            return
        try:
            value = json.loads(self.text)
        except (ValueError, RecursionError):
            return
        pending = value if isinstance(value, list) else [value]
        for node in pending[:30]:
            if not isinstance(node, dict):
                continue
            if isinstance(node.get("@graph"), list):
                self.products.extend(
                    x
                    for x in node["@graph"][:30]
                    if isinstance(x, dict) and x.get("@type") == "Product"
                )
            elif node.get("@type") == "Product":
                self.products.append(node)


def candidates(research, case):
    result = []
    edit = research.edit_record(case.ecomm_id)
    saved = (edit.fields or {}).get("media", []) if edit else []
    for media in saved:
        current = media_grant_current(research, case, media)
        result.append(
            {
                **media,
                "ecomm_id": case.ecomm_id,
                "origin": "SAVED_EDITOR",
                "authorization": "APPROVED_CURRENT"
                if current
                else "PENDING_PERMISSION",
                "blockers": []
                if current
                else ["La disponibilidad pública no acredita permiso comercial"],
            }
        )
    for doc in research.documents(case.ecomm_id)[:10]:
        body = doc.body
        from .openai_response_contract import excluded_source
        if excluded_source((body.get("source") or {}).get("reference_url") or ""):
            continue
        if body.get("parse_status") != "TEXT_EXTRACTED" or research.identity_blockers(
            case, doc
        ):
            continue
        if (body.get("original") or {}).get("content_type") != "text/html":
            continue
        encoded = body.get("original_base64")
        if not isinstance(encoded, str) or len(encoded) > 5600000:
            continue
        try:
            raw = base64.b64decode(encoded, validate=True)
            if len(raw) > 4 * 1024 * 1024:
                continue
            from hashlib import sha256

            if sha256(raw).hexdigest() != body["original"]["sha256"]:
                continue
            parser = ProductResources()
            parser.feed(raw.decode("utf-8", "strict"))
        except (ValueError, UnicodeError, RecursionError, KeyError, TypeError):
            continue
        identity = body.get("identity") or {}
        if not str(identity.get("name") or "").strip() or not identity.get(
            "presentation"
        ):
            continue
        matched = [
            p
            for p in parser.products
            if str(p.get("name", "")).strip().casefold()
            == str(identity.get("name", "")).strip().casefold()
        ]
        # New HTML metadata comes from the resource-limited isolated reader.
        # Older JSON-LD originals keep their previous stdlib-only fallback.
        extracted = body.get("product_resources") or {}
        if extracted.get("name") == identity.get("name"):
            product = extracted
        elif len(matched) == 1:
            product = matched[0]
        else:
            continue
        codes = [
            str(product[k])
            for k in ("gtin", "gtin13", "gtin12", "gtin14", "gtin8")
            if product.get(k)
        ]
        from app.services.ecomm_api_product_workspace_service import (
            _gtin_check_digit_valid,
        )

        if any(not _gtin_check_digit_valid(code) for code in codes):
            continue
        if codes and (
            len({x.zfill(14) for x in codes}) > 1
            or case.identity.get("ean")
            and any(x.zfill(14) != str(case.identity["ean"]).zfill(14) for x in codes)
        ):
            continue
        source = body.get("source") or {}
        for kind, value in (
            ("IMAGE", product.get("image")),
            ("VIDEO", product.get("video")),
        ):
            values = value if isinstance(value, list) else [value] if value else []
            for value in values[:10]:
                if isinstance(value, dict):
                    value = value.get("contentUrl") or value.get("url") or value.get("embedUrl")
                if not isinstance(value, str):
                    continue
                url = urljoin(source.get("reference_url", ""), value)
                if not safe_media_url(url) or any(row["url"] == url for row in result):
                    continue
                result.append(
                    {
                        "kind": kind,
                        "url": url,
                        "source_url": source.get("reference_url"),
                        "alt": identity.get("name", "")[:180],
                        "presentation": identity.get("presentation"),
                        "ecomm_id": case.ecomm_id,
                        "document_id": doc.id,
                        "document_version": doc.version,
                        "original_sha256": body["original"]["sha256"],
                        "origin": "ARCHIVED_PRODUCT_METADATA",
                        "identity_status": "MATCHED_ARCHIVED_PRODUCT_METADATA",
                        "discovery_status": "ALREADY_ARCHIVED_NOT_DOWNLOADED_AGAIN",
                        "source_review_state": source.get("review_state"),
                        "authorization": "PENDING_PERMISSION",
                        "blockers": [
                            "Recurso candidato del producto exacto; falta autorización comercial documentada"
                        ],
                    }
                )
    return result[:30]
