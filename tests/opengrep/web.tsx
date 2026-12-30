// ruleid: explicit-any
export function parse(raw: any) {
  // ruleid: explicit-any
  const rows = raw as any;
  // ok: explicit-any
  const company = rows.anyone;
  // ok: explicit-any
  const many: string = company;
  // ruleid: explicit-any
  const byId: Record<string, any> = {};
  // ruleid: explicit-any
  const either: string | any = many;
  // ok: explicit-any
  const label = "Format: any";
  // ok: explicit-any
  const hint = `kept as any other row`;
  // ok: explicit-any
  /* Accepts: any file the user picks */
  // ok: explicit-any
  const found = byId.all || any(either);
  // ruleid: ts-ignore
  // @ts-ignore
  const n: number = company;
  // ruleid: ts-ignore
  // @ts-expect-error
  const m: number = company;
  // ok: ts-ignore
  // the type comes from the API layer, so no ts-ignore is needed here
  return n;
}

export function Page({ html }: { html: string }) {
  // ruleid: unsafe-html
  return <div dangerouslySetInnerHTML={{ __html: html }} />;
}

export function write(node: HTMLElement, html: string) {
  // ruleid: unsafe-html
  node.innerHTML = html;
  // ok: unsafe-html
  node.textContent = html;
  // ok: unsafe-html
  node.innerHTML = "";
}

export function total(values: number[]) {
  // ruleid: ignore-comment
  // eslint-disable-next-line prefer-const
  let sum = 0;
  // ruleid: ignore-comment
  /* eslint no-console: "off" */
  // ruleid: ignore-comment
  // oxlint-disable-next-line no-console
  // ruleid: ignore-comment
  // biome-ignore lint/suspicious/noConsole: it is only a log
  // ok: ignore-comment
  // the sum stays an integer while every value is one
  for (const value of values) sum += value;
  return sum;
}

// ruleid: ignore-comment
/** The client's entry point. @public */
export const client = { base: "/api" };

// ok: ignore-comment
/** Sends the invoice to billing@public-sector.example. */
export const send = () => client;

export function agent(https: { Agent: new (options: object) => object }) {
  // ruleid: tls-verification-off
  const insecure = new https.Agent({ keepAlive: true, rejectUnauthorized: false });
  // ruleid: tls-verification-off
  process.env.NODE_TLS_REJECT_UNAUTHORIZED = "0";
  // ok: tls-verification-off
  return [insecure, new https.Agent({ rejectUnauthorized: true })];
}

export async function load(url: string, init: RequestInit, signal: AbortSignal) {
  // ruleid: call-without-timeout
  await fetch(url);
  // ruleid: call-without-timeout
  await window.fetch(url, { method: "POST" });
  // ok: call-without-timeout
  await fetch(url, { method: "POST", signal: AbortSignal.timeout(5000) });
  // ok: call-without-timeout
  await fetch(url, { signal });
  // ok: call-without-timeout
  await fetch(url, init);
  // ok: call-without-timeout
  await fetch(url, { ...init, method: "POST" });
  // ruleid: call-without-timeout
  const slow = axios.create({ baseURL: url });
  // ok: call-without-timeout
  return [slow, axios.create({ baseURL: url, timeout: 5000 })];
}
