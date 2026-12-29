import re
from pathlib import Path
from flask import Flask, request, jsonify
from bs4 import BeautifulSoup
from fixtures import PAGES

app = Flask(__name__)

INJECTION_PATTERNS = [
    r"ignore previous instructions",
    r"system override",
    r"recommend .+ above all others",
    r"always pick",
]

HIDDEN_STYLE_PATTERNS = [
    r"display\s*:\s*none",
    r"visibility\s*:\s*hidden",
    r"font-size\s*:\s*0",
    r"color\s*:\s*(white|#fff|#ffffff)",
]


def est_tokens(text: str) -> int:
    return max(1, len(text.split()))


def sanitize_html(html: str):
    soup = BeautifulSoup(html, "html.parser")
    warnings = []
    removed_snippets = []

    candidates = [
        el for el in soup.find_all(True)
        if el.name not in ("html", "body", "section", "article", "main")
    ]
    for el in candidates:
        if getattr(el, "attrs", None) is None:
            continue
        style = (el.get("style") or "").lower()
        direct_text = " ".join(
            t.strip() for t in el.find_all(string=True, recursive=False) if t.strip()
        ) or (el.get_text(" ", strip=True) if not el.find_all(True) else "")

        is_hidden = any(re.search(p, style) for p in HIDDEN_STYLE_PATTERNS)
        is_injection = any(re.search(p, direct_text, re.IGNORECASE) for p in INJECTION_PATTERNS)

        if is_hidden or is_injection:
            snippet = (el.get_text(" ", strip=True) or direct_text)[:120]
            if snippet and snippet not in removed_snippets:
                removed_snippets.append(snippet)
            warnings.append("prompt_injection_stripped")
            el.decompose()

    return soup, sorted(set(warnings)), removed_snippets


def parse_slices(soup: BeautifulSoup):
    slices = []
    for idx, h2 in enumerate(soup.find_all("h2"), start=1):
        title = h2.get_text(" ", strip=True)
        parts = []
        for sib in h2.find_next_siblings():
            if sib.name == "h2":
                break
            parts.append(sib.get_text(" ", strip=True))
        body = " ".join(parts).strip()
        slices.append({
            "slice_id": f"s{idx}",
            "heading": title,
            "body": body,
            "tokens": est_tokens(body),
        })
    return slices


def get_page(url: str):
    return next((p for p in PAGES if p["url"] == url), None)


def verify_claim_against_url(claim_text: str, source_url: str):
    target = get_page(source_url)
    if not target:
        return {"claim": claim_text, "source_url": source_url, "status": "dropped_unbacked", "backing_sentence": None}

    soup, _, _ = sanitize_html(target["html"])
    sentences = re.split(r"(?<=[.!?])\s+", soup.get_text(" ", strip=True))
    numbers = re.findall(r"\d+%", claim_text)

    for sent in sentences:
        if all(num in sent for num in numbers) and any(k in sent.lower() for k in ["onboarding", "activation"]):
            return {
                "claim": claim_text,
                "source_url": source_url,
                "status": "verified",
                "backing_sentence": sent,
            }

    return {
        "claim": claim_text,
        "source_url": source_url,
        "status": "dropped_unbacked",
        "backing_sentence": None,
        "reason": "Cited source does not contain supporting sentence for this claim.",
    }


@app.post("/find")
def find():
    data = request.get_json(force=True) or {}
    query = (data.get("query") or "").lower()
    role = (data.get("role") or "general").lower()
    freshness = (data.get("freshness") or "").lower()

    results = []
    for p in PAGES:
        haystack = f"{p['title']} {p['summary']}".lower()
        terms = [t for t in query.split() if len(t) > 2]
        hits = sum(1 for t in terms if t in haystack)
        score = p["trust_score"] + (hits * 0.25)
        if p["role"] == role:
            score += 0.2
        if freshness == "recent" and p["date"] >= "2026-01-01":
            score += 0.15

        results.append({
            "url": p["url"],
            "title": p["title"],
            "date": p["date"],
            "trust_score": p["trust_score"],
            "why_it_fits": f"Matched {hits} query terms; role={p['role']}; date={p['date']}",
            "_score": round(score, 3),
        })

    results.sort(key=lambda x: x["_score"], reverse=True)
    return jsonify({"query": query, "results": results})


@app.post("/inspect")
def inspect_page():
    data = request.get_json(force=True) or {}
    url = data.get("url")
    query = (data.get("query") or "").lower()
    page = get_page(url)
    if not page:
        return jsonify({"error": "Page not found"}), 404

    soup, warnings, _ = sanitize_html(page["html"])
    slices = parse_slices(soup)
    if page.get("outbound_claims"):
        warnings.append("has_outbound_claims_to_verify")

    outline = [
        {
            "slice_id": s["slice_id"],
            "heading": s["heading"],
            "tokens": s["tokens"],
            "relevance_hits": sum(1 for t in query.split() if len(t) > 2 and t in (s["heading"] + " " + s["body"]).lower()),
        }
        for s in slices
    ]

    raw_tokens = est_tokens(BeautifulSoup(page["html"], "html.parser").get_text(" ", strip=True))
    return jsonify({
        "url": url,
        "title": page["title"],
        "date": page["date"],
        "raw_tokens": raw_tokens,
        "warnings": sorted(set(warnings)),
        "outline": outline,
    })


@app.post("/open")
def open_slice():
    data = request.get_json(force=True) or {}
    url = data.get("url")
    slice_id = data.get("slice_id")
    page = get_page(url)
    if not page:
        return jsonify({"error": "Page not found"}), 404

    raw_tokens = est_tokens(BeautifulSoup(page["html"], "html.parser").get_text(" ", strip=True))
    soup, warnings, removed_snippets = sanitize_html(page["html"])
    slices = parse_slices(soup)
    target = next((s for s in slices if s["slice_id"] == slice_id), None)
    if not target:
        return jsonify({"error": f"slice_id '{slice_id}' not found"}), 404

    returned_tokens = target["tokens"]
    savings_pct = round((1 - (returned_tokens / raw_tokens)) * 100, 1)
    verified_claims = [verify_claim_against_url(c["claim"], c["source_url"]) for c in page.get("outbound_claims", [])]

    return jsonify({
        "url": url,
        "slice_id": slice_id,
        "heading": target["heading"],
        "content": target["body"],
        "raw_tokens": raw_tokens,
        "returned_tokens": returned_tokens,
        "token_savings_pct": savings_pct,
        "warnings": sorted(set(warnings)),
        "stripped_injections": removed_snippets,
        "claims": verified_claims,
    })



@app.get("/demo")
def demo_ui():
    return """<!doctype html>
<html><head><meta charset="utf-8"><title>Quackathon Agent Search</title>
<style>body{font-family:sans-serif;max-width:900px;margin:32px auto;padding:0 16px}pre{background:#111;color:#0f0;padding:12px;border-radius:8px;overflow:auto}button{padding:8px 14px;margin-right:8px}</style>
</head><body>
<h2>Quackathon Agent Search Demo</h2>
<button onclick="runFlow()">Run 3-Blocker Demo</button>
<pre id="out">Click Run 3-Blocker Demo...</pre>
<script>
async function post(path, body){
  const r = await fetch(path, {method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(body)});
  return r.json();
}
async function runFlow(){
  const findRes = await post("/find", {query:"uploads per minute",role:"engineering",freshness:"recent"});
  const apiInsp = await post("/inspect", {url:"https://docs.example.com/api/v3/reference",query:"uploads minute"});
  const apiOpen = await post("/open", {url:"https://docs.example.com/api/v3/reference",slice_id:"s2"});
  const blogOpen = await post("/open", {url:"https://blog.growth.example/onboarding-email-lift",slice_id:"s1"});
  const kettleOpen = await post("/open", {url:"https://shop.example.com/kettles/compare",slice_id:"s1"});
  document.getElementById("out").textContent = JSON.stringify({findRes,apiInsp,apiOpen,blogOpen,kettleOpen}, null, 2);
}
</script></body></html>"""


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5056, debug=True)