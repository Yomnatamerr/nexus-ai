const baseUrl = (import.meta.env.VITE_API_BASE_URL ?? "").replace(/\/$/, "");

export async function getReadiness(signal: AbortSignal): Promise<boolean> {
  const response = await fetch(`${baseUrl}/health/ready`, { signal });
  return response.ok;
}
