const apiUrl = (process.env.NEXT_PUBLIC_API_URL || "http://127.0.0.1:8000").replace(/\/$/, "");

export type Business = {
  id: string;
  name: string;
  role: "owner" | "member";
  created_at: string;
};

export async function getHealth() {
  const response = await fetch(`${apiUrl}/health`, { cache: "no-store" });
  if (!response.ok) throw new Error("Health check failed");
  return (await response.json()) as { status: string };
}

export class BusinessError extends Error {
  constructor(public status: number, detail?: string) {
    super(status === 401 ? "Your session expired. Sign in again." : detail || "Business request failed.");
  }
}

export async function requestResponse(token: string, options: RequestInit, path = "") {
  const response = await fetch(`${apiUrl}/businesses${path}`, {
    ...options,
    cache: "no-store",
    headers: {
      Authorization: `Bearer ${token}`,
      ...options.headers,
      ...(options.body instanceof Blob ? { "Content-Type": options.body.type } : options.body ? { "Content-Type": "application/json" } : {}),
    },
  });
  if (!response.ok) {
    const { detail } = await response.json().catch(() => ({}));
    const message = Array.isArray(detail)
      ? detail.map(item => item.loc?.slice(1).join(" ") + " — " + item.msg).join(". ")
      : typeof detail === "string" ? detail : undefined;
    throw new BusinessError(response.status, message);
  }
  return response;
}

export async function request(token: string, options: RequestInit, path = "") {
  return (await requestResponse(token, options, path)).json();
}

export function getBusinesses(token: string, signal: AbortSignal): Promise<Business[]> {
  return request(token, { signal });
}

export function createBusiness(token: string, name: string): Promise<{ id: string }> {
  return request(token, { method: "POST", body: JSON.stringify({ name }) });
}
