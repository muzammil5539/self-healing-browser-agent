"""Turn the live page into a short list of things the agent can act on.

Two kinds of entries come back:
  * "element": inputs, buttons and links, with the attributes we can build
    selectors from (id, name, placeholder, text, ...).
  * "list": groups of repeated text blocks that share a tag and classes,
    which is what the agent extracts data from.
"""

SNAPSHOT_JS = r"""
() => {
  const out = [];
  const clean = (t) => (t || "").replace(/\s+/g, " ").trim().slice(0, 80);
  const visible = (el) => {
    const r = el.getBoundingClientRect();
    const s = getComputedStyle(el);
    return r.width > 0 && r.height > 0 && s.visibility !== "hidden" && s.display !== "none";
  };
  const ours = (el) => el.closest("#agent-overlay");
  const actionable = "input, button, a[href], select, textarea, [role=button], [role=link]";
  document.querySelectorAll(actionable).forEach((el) => {
    if (ours(el) || !visible(el)) return;
    const tag = el.tagName.toLowerCase();
    const type = (el.getAttribute("type") || "").toLowerCase();
    if (tag === "input" && type === "hidden") return;
    const isField = tag === "textarea" || (tag === "input" && !["submit", "button", "reset"].includes(type));
    out.push({
      kind: "element", tag, type,
      id: el.id || "",
      name: el.getAttribute("name") || "",
      testid: el.getAttribute("data-testid") || "",
      aria: el.getAttribute("aria-label") || "",
      placeholder: el.getAttribute("placeholder") || "",
      value: tag === "input" && ["submit", "button"].includes(type) ? el.value : "",
      text: isField ? "" : clean(el.innerText || el.textContent),
      href: el.getAttribute("href") || "",
      label: clean(el.labels && el.labels[0] ? el.labels[0].innerText : ""),
      field: isField,
      filled: isField ? Boolean(el.value) : false,
      nth: Array.from(document.getElementsByTagName(el.tagName)).indexOf(el),
    });
  });
  // Repeated leaf text blocks with the same tag + classes are candidate lists.
  const groups = new Map();
  document.querySelectorAll("body *").forEach((el) => {
    if (ours(el) || el.children.length > 0 || !el.classList.length || !visible(el)) return;
    const text = clean(el.innerText);
    if (text.length < 20) return;
    const key = el.tagName.toLowerCase() + "|" + [...el.classList].sort().join(" ");
    const g = groups.get(key) || { count: 0, text };
    g.count += 1;
    groups.set(key, g);
  });
  for (const [key, g] of groups) {
    if (g.count < 2) continue;
    const [tag, classes] = key.split("|");
    out.push({ kind: "list", tag, classes: classes.split(" "), count: g.count, text: g.text });
  }
  return out;
}
"""

FINGERPRINT_KEYS = (
    "kind", "tag", "type", "id", "name", "testid", "aria", "placeholder",
    "value", "text", "href", "label", "classes", "count",
)


def take(page) -> list[dict]:
    """Snapshot the page; each entry gets an index "i" the LLM can refer to."""
    elements = page.evaluate(SNAPSHOT_JS)
    for i, el in enumerate(elements):
        el["i"] = i
    return elements


def fingerprint(el: dict) -> dict:
    """What we remember about an element so we can recognise it later."""
    return {k: el[k] for k in FINGERPRINT_KEYS if k in el}


def describe(el: dict) -> str:
    """One readable line per element, used in LLM prompts and logs."""
    if el["kind"] == "list":
        return f'list {el["tag"]}.{".".join(el["classes"])} x{el["count"]} first="{el["text"][:60]}"'
    parts = [el["tag"]]
    for key in ("type", "id", "name", "aria", "placeholder", "label", "value", "text", "href"):
        if el.get(key):
            parts.append(f'{key}="{el[key]}"')
    if el.get("field"):
        parts.append("(filled)" if el.get("filled") else "(empty)")
    return " ".join(parts)
