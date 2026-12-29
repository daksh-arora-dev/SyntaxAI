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
  constructor(public status: number) {
    super(status === 401 ? "Your session expired. Sign in again." : "Business request failed.");
  }
}

async function request(token: string, options: RequestInit) {
  const response = await fetch(`${apiUrl}/businesses`, {
    ...options,
    cache: "no-store",
    headers: {
      Authorization: `Bearer ${token}`,
      ...(options.body ? { "Content-Type": "application/json" } : {}),
    },
  });
  if (!response.ok) throw new BusinessError(response.status);
  return response.json();
}

export function getBusinesses(token: string, signal: AbortSignal): Promise<Business[]> {
  return request(token, { signal });
}

export function createBusiness(token: string, name: string): Promise<{ id: string }> {
  return request(token, { method: "POST", body: JSON.stringify({ name }) });
}
