const API_BASE_URL =
  process.env.NEXT_PUBLIC_API_BASE_URL?.replace(/\/$/, "") ?? "http://127.0.0.1:8000";

function apiUrl(path: string) {
  if (
    API_BASE_URL === "http://127.0.0.1:8000" &&
    typeof window !== "undefined" &&
    window.location.hostname === "localhost"
  ) {
    return "http://localhost:8000" + path;
  }
  return API_BASE_URL + path;
}

export class ApiError extends Error {
  constructor(
    message: string,
    public status: number,
  ) {
    super(message);
  }
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers);
  if (!(init.body instanceof FormData) && init.body) {
    headers.set("Content-Type", "application/json");
  }

  const response = await fetch(apiUrl(path), {
    cache: "no-store",
    ...init,
    headers,
    credentials: "include",
  });

  if (!response.ok) {
    let message = `Request failed (${response.status})`;
    try {
      const body = await response.json();
      if (typeof body.detail === "string") message = body.detail;
    } catch {
      // Keep the status-based fallback.
    }
    throw new ApiError(message, response.status);
  }

  if (response.status === 204) {
    return undefined as T;
  }
  return response.json() as Promise<T>;
}

export const api = {
  get: <T>(path: string) => request<T>(path, { method: "GET" }),
  put: <T>(path: string, body: unknown) => request<T>(path, { method: "PUT", body: JSON.stringify(body) }),
  post: <T>(path: string, body?: unknown, correlationId?: string) =>
    request<T>(path, {
      method: "POST",
      headers: correlationId ? { "X-Request-ID": correlationId } : undefined,
      body: body instanceof FormData ? body : JSON.stringify(body),
    }),
  delete: <T>(path: string, correlationId?: string) => request<T>(path, {
    method: "DELETE", headers: correlationId ? { "X-Request-ID": correlationId } : undefined,
  }),
  download: async (path: string) => {
    const response = await fetch(apiUrl(path), { credentials: "include" });
    if (!response.ok) throw new ApiError("Download failed", response.status);
    return response.blob();
  },
};


export function upload<T>(path: string, file: File, progress: (percent: number) => void) {
  return new Promise<T>((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    xhr.open("POST", apiUrl(path));
    xhr.withCredentials = true;
    xhr.responseType = "json";
    xhr.timeout = 180000;
    xhr.upload.onprogress = ({ lengthComputable, loaded, total }) => {
      if (lengthComputable) progress(Math.floor(100 * loaded / total));
    };
    xhr.onerror = () => reject(new Error("Connection lost. Check the library before retrying."));
    xhr.ontimeout = () => reject(new Error("Upload timed out. Check the library before retrying."));
    xhr.onload = () => {
      if (xhr.status >= 200 && xhr.status < 300 && xhr.response?.id) resolve(xhr.response);
      else reject(new Error(typeof xhr.response?.detail === "string"
        ? xhr.response.detail : "Upload failed (HTTP " + xhr.status + ")"));
    };
    const form = new FormData();
    form.append("file", file);
    xhr.send(form);
  });
}
