// Backend URL. Set VITE_API_URL in .env.local (see .env.example); falls back to the local dev server.
export const API_URL: string = import.meta.env.VITE_API_URL ?? "http://localhost:8000";
