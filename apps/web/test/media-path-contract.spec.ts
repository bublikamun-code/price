import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'

import { afterEach, describe, expect, it, vi } from 'vitest'

import { useMediaPath } from '../composables/useMediaPath'

const webRoot = resolve(__dirname, '..')
const read = (path: string) => readFileSync(resolve(webRoot, path), 'utf8')

/** Подмена runtime-конфига: префикс публикации приходит из NUXT_PUBLIC_API_BASE. */
function withApiBase(apiBase: string): void {
  vi.stubGlobal('useRuntimeConfig', () => ({ public: { apiBase } }))
}

afterEach(() => vi.unstubAllGlobals())

describe('useMediaPath', () => {
  it('adds the publication prefix to a relative v2 media path', () => {
    withApiBase('/price')
    const { mediaUrl } = useMediaPath()

    expect(mediaUrl('/api/v2/media/0f0f0f0f-0000-4000-8000-000000000000')).toBe(
      '/price/api/v2/media/0f0f0f0f-0000-4000-8000-000000000000',
    )
  })

  it('keeps the size query parameter after the prefix', () => {
    withApiBase('/price')
    const { mediaUrl } = useMediaPath()

    expect(mediaUrl('/api/v2/media/abc?size=thumb')).toBe('/price/api/v2/media/abc?size=thumb')
  })

  it('leaves the path as is on a plain stand without a prefix', () => {
    withApiBase('')
    const { mediaUrl } = useMediaPath()

    expect(mediaUrl('/api/v2/media/abc?size=thumb')).toBe('/api/v2/media/abc?size=thumb')
  })

  it('does not touch an absolute URL of another origin', () => {
    withApiBase('/price')
    const { mediaUrl } = useMediaPath()

    expect(mediaUrl('https://cdn.example/media/abc')).toBe('https://cdn.example/media/abc')
    expect(mediaUrl('http://cdn.example/media/abc')).toBe('http://cdn.example/media/abc')
  })

  it('returns null when there is no frame at all', () => {
    withApiBase('/price')
    const { mediaUrl } = useMediaPath()

    expect(mediaUrl(null)).toBeNull()
    expect(mediaUrl(undefined)).toBeNull()
    expect(mediaUrl('')).toBeNull()
  })
})

describe('media URL goes into <img> only through the prefix helper', () => {
  // Регресс-guard §16 п.47: `<img src>` уходит в браузер напрямую, мимо
  // ofetch, поэтому префикс публикации в нём не применяется. Сырой
  // `props.media?.url` в `<img>` = фото уходит в корень домена (404 у всех
  // товаров кабинета).
  it('routes the thumbnail URL of the product photo through mediaUrl', () => {
    const photo = read('components/commerce/ProductPhoto.vue')

    expect(photo).toContain('useMediaPath')
    expect(photo).toContain('mediaUrl(props.media?.url)')
    expect(photo).not.toMatch(/:src="props\.media\?\.url"/)
    expect(photo).not.toMatch(/:src="props\.media\.url"/)
  })

  it('keeps the gallery of the product page on the same component', () => {
    const detail = read('pages/catalog/[sku].vue')

    // Крупный кадр и превью ленты идут через ProductPhoto — префикс
    // добавляется один раз, внутри компонента.
    expect(detail).toContain(':media="activeMediaLarge"')
    expect(detail).toContain(':media="frame"')
    expect(detail).not.toMatch(/:src="frame\.url"/)
  })
})
