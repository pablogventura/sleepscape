export async function api<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`api/v1/${path}`, {
    headers: { "Content-Type": "application/json", ...(init?.headers ?? {}) },
    ...init,
  });
  if (!response.ok) {
    const body = await response.json().catch(() => ({ detail: response.statusText }));
    throw new Error(body.detail ?? "request failed");
  }
  return response.json() as Promise<T>;
}
