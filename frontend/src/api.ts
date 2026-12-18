export type User = {id: number; login: string};
export type Rights = {can_read: boolean; can_update: boolean; can_delete: boolean};
export type Idea = {id: number; owner_id: number; owner_login: string; is_owner: boolean; permissions: Rights; text: string | null; worked: boolean | null};
export type Grant = Rights & {user_id: number; login: string};
export class ApiError extends Error {
  constructor(public status: number, message: string) { super(message); }
}
export async function api<T>(path: string, method = 'GET', body?: unknown): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`/api${path}`, {method, credentials: 'same-origin', headers: body === undefined ? {} : {'Content-Type': 'application/json'}, body: body === undefined ? undefined : JSON.stringify(body)});
  } catch { throw new Error('Не удалось связаться с сервером. Проверьте соединение и повторите.'); }
  if (!response.ok) {
    const data = await response.json().catch(() => ({}));
    const detail = data.detail;
    const message = typeof detail === 'string' ? detail : Array.isArray(detail) ? detail.map((e: {message?: string}) => e.message || 'Ошибка валидации.').join(' ') : 'Не удалось выполнить запрос.';
    if (response.status === 401 && path !== '/login' && path !== '/me') window.dispatchEvent(new Event('session-expired'));
    throw new ApiError(response.status, message);
  }
  return response.status === 204 ? undefined as T : response.json();
}
export function errorText(error: unknown) { return error instanceof Error ? error.message : 'Произошла ошибка.'; }
