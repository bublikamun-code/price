/**
 * Путь к изображению v2-контракта (`/api/v2/media/{mediaId}`, §16 п.37).
 *
 * API отдаёт `url` относительным путём от корня домена — это стабильный
 * v2-эндпоинт, одинаковый для всех клиентов, включая нативные (§6.1
 * NATIVE_API_CONTRACT). При этом `<img src>` собирается строкой и уходит в
 * браузер напрямую, мимо ofetch, — то есть `baseURL` ofetch к нему не
 * применяется. При публикации под префиксом (`/price`, §16 п.46) такой URL
 * уходил в корень домена, где живёт другое приложение, и фото в кабинете не
 * отображалось (404) — у всех товаров сразу.
 *
 * Поэтому префикс публикации подставляется явно, тем же `apiPath`, что и
 * остальные URL мимо ofetch (SSE-стрим, фото витрины, PDF-каталог).
 *
 * Отличается от `useProductPhoto` (ключ S3 → `/api/v1/files/photo`) и от
 * `usePublicPhoto` (ключ S3 → `/api/v1/public/photo`): здесь ключ уже
 * превращён в media-ресурс бэкендом, наружу отдаётся только id и стабильный
 * путь.
 */
import { apiPath } from '../utils/api-path'

export function useMediaPath() {
  const base = useRuntimeConfig().public.apiBase

  /**
   * URL изображения по media-ресурсу v2-контракта.
   * null → у вызывающего нет кадра (показываем заглушку).
   */
  function mediaUrl(url: string | null | undefined): string | null {
    if (!url) return null
    // Абсолютный URL — чужой origin (например, CDN): не трогаем.
    if (/^https?:\/\//i.test(url)) return url
    return apiPath(url, base)
  }

  return { mediaUrl }
}
