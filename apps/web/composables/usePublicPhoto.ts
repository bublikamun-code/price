/**
 * Фото публичной витрины (/brands, /brands/[slug]).
 *
 * Публичные фото отдаёт `GET /api/v1/public/photo?key=…` (§16 п.29, п.45):
 * белый список ключей — `photos-series/…` и галерейные `photos-product/<uuid>/<8hex>.webp`.
 *
 * Ключ приходит с бэкенда; сам URL собирается строкой и уходит в браузер
 * напрямую (`<img src>`), мимо ofetch — значит, базовый путь публикации
 * (`/price`) в него не подставляется. Без apiPath фото уходило бы в корень
 * домена и ломалось (404) на боевом стенде.
 *
 * Если ключ — http(s)-ссылка, отдаём её как есть (внешний источник).
 */
import { apiPath } from '../utils/api-path'

export function usePublicPhoto() {
  const base = useRuntimeConfig().public.apiBase

  /** URL публичного фото по ключу. null → у вызывающего нет фото. */
  function photoUrl(key: string | null | undefined): string | null {
    if (!key) return null
    if (/^https?:\/\//i.test(key)) return key
    return apiPath(`/api/v1/public/photo?key=${encodeURIComponent(key)}`, base)
  }

  /**
   * Откат с миниатюры на large, если thumbnail не отдался (404/ошибка).
   *
   * Миниатюра — производная от large по конвенции загрузчика (§16 п.17),
   * поэтому она может отсутствовать в бакете; тогда карточка показывает
   * полноразмерный кадр, а не пустую рамку.
   */
  function onThumbError(event: Event, largeKey?: string | null): void {
    const img = event.target as HTMLImageElement | null
    if (!img) return
    const fallback = photoUrl(largeKey)
    if (!fallback || img.src === fallback) return
    img.src = fallback
  }

  return { photoUrl, onThumbError }
}
