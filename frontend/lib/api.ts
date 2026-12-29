const apiUrl = process.env.NEXT_PUBLIC_API_URL ?? "http://127.0.0.1:8000";

export async function getHealth() {
  const response = await fetch(`${apiUrl}/health`, { cache: "no-store" });
  if (!response.ok) throw new Error("Health check failed");
  return (await response.json()) as { status: string };
}
