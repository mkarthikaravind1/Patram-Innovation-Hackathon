const BASE = "api";

async function call(path, options) {
  const response = await fetch(`${BASE}/${path}`, options);
  if (!response.ok) {
    const body = await response.json().catch(() => ({}));
    throw new Error(body.detail || `Request failed (${response.status})`);
  }
  return response.json();
}

export const info = () => call("info");
export const results = () => call("results");
export const sample = (id, threshold) => call(`samples/${id}?threshold=${threshold}`);
export const imageUrl = (id) => `${BASE}/samples/${id}/image`;
export const tradeoff = (threshold) => call(`tradeoff?threshold=${threshold}`);
export const read = (file, threshold) => call(`read?threshold=${threshold}`, { method: "POST", body: file });
export const check = (values) =>
  call("check", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(values) });
