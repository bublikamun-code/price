import { readFileSync } from 'node:fs'
import { dirname, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'
import { describe, expect, it } from 'vitest'

// ============================================================
//  Контракт публичной витрины брендов (/brands, /brands/[slug]).
//
//  Страницы проверяются по исходнику: это декларативные SFC без
//  экспортируемых констант, которые можно импортировать в тест.
//
//  Что здесь защищаем:
//    * витрина остаётся публичной (без цен, остатков и ПДн);
//    * фото берётся через публичный эндпоинт с корректным префиксом
//      публикации (/price) — иначе фото не грузится (был баг);
//    * страница бренда не впирает в себя весь каталог: товары идут
//      постранично, а поиск ограничен загруженной выборкой.
// ============================================================

const webRoot = resolve(dirname(fileURLToPath(import.meta.url)), '..')
const read = (relativePath: string) => readFileSync(resolve(webRoot, relativePath), 'utf8')

const brandsIndex = read('pages/brands/index.vue')
const brandDetail = read('pages/brands/[slug].vue')
const publicPhoto = read('composables/usePublicPhoto.ts')
const css = read('assets/css/public-brand.css')

describe('публичная витрина брендов', () => {
  it('открыта без авторизации и не тянет приватные данные', () => {
    for (const source of [brandsIndex, brandDetail]) {
      expect(source).not.toContain('middleware:')
      expect(source).not.toContain("layout: 'client'")
      expect(source).not.toContain("layout: 'manager'")
      expect(source).not.toContain('useApiV2')
      expect(source).not.toContain('useCartV2')
      // Приватные эндпоинты клиентского кабинета на публичной витрине
      // выводить нельзя (цены, остатки, заявки, ПДн).
      for (const privatePath of [
        "'/api/v2/orders'",
        "'/api/v2/cart'",
        "'/api/v1/orders'",
        "'/api/v1/favorites'",
        "'/api/v1/files'",
        "'/api/v1/dashboard'",
      ]) {
        expect(source).not.toContain(privatePath)
      }
    }
  })

  it('витрина брендов показывает состав каталога, поиск и переход в кабинет', () => {
    expect(brandsIndex).toContain("'/api/v1/public/brands'")
    expect(brandsIndex).toContain('class="brand-trade"')
    expect(brandsIndex).toContain('class="brand-grid"')
    expect(brandsIndex).toContain('class="brand-search"')
    expect(brandsIndex).toContain('class="brand-stats"')
    expect(brandsIndex).toContain('to="/login"')
    // Карточка бренда ведёт на страницу бренда.
    expect(brandsIndex).toContain(':to="`/brands/${encodeURIComponent(b.slug)}`"')
    // Счётчики берутся из ответа API, а не из констант страницы.
    expect(brandsIndex).toContain('series_count')
    expect(brandsIndex).toContain('products_count')
  })

  it('страница бренда показывает серии, номенклатуру, поиск и CTA', () => {
    expect(brandDetail).toContain('/api/v1/public/brands/${encodeURIComponent(slug.value)}')
    expect(brandDetail).toContain('/api/v1/public/series/${encodeURIComponent(s.slug)}/products')
    expect(brandDetail).toContain('class="brand-trade"')
    expect(brandDetail).toContain('class="brand-goods"')
    expect(brandDetail).toContain('class="brand-good"')
    expect(brandDetail).toContain('class="brand-search"')
    expect(brandDetail).toContain('class="brand-series-nav"')
    expect(brandDetail).toContain('to="/login"')
    expect(brandDetail).toContain('class="brand-stats"')
  })

  it('не выводит на витрине цен, остатки и скидки', () => {
    for (const source of [brandsIndex, brandDetail]) {
      expect(source).not.toContain('base_price')
      expect(source).not.toContain('override_price')
      expect(source).not.toContain('stock_status')
      expect(source).not.toMatch(/\bdiscount\b/i)
    }
  })

  it('берёт фото через публичный эндпоинт и учитывает префикс публикации', () => {
    // Регресс-guard: без apiPath фото уходило в корень домена и ломалось
    // на публикации под /price (404 на <img>).
    expect(publicPhoto).toContain('apiPath')
    expect(publicPhoto).toContain('/api/v1/public/photo?key=')
    expect(brandDetail).toContain('usePublicPhoto')
    expect(brandsIndex).toContain('usePublicPhoto')
    // Прямой строкой путь собираться не должен.
    expect(brandDetail).not.toContain("return `/api/v1/public/photo")
  })

  it('грузит в карточках миниатюры, а не полноразмерные фото', () => {
    // Миниатюра 400×400 (photo_thumb) — втрое меньше байт, чем large 1200×1200;
    // при её отсутствии карточка откатывается на large (onThumbError).
    for (const source of [brandDetail, brandsIndex]) {
      expect(source).toContain('photo_thumb')
      expect(source).toContain('onThumbError')
    }
  })

  it('подгружает номенклатуру постранично и не грузит весь каталог сразу', () => {
    expect(brandDetail).toContain('const API_PAGE_SIZE = 200')
    expect(brandDetail).toContain('const PAGE_STEP = 24')
    expect(brandDetail).toContain('async function showMore')
    expect(brandDetail).toContain('series.loadingMore')
  })

  it('даёт ссылку на публичный PDF-каталог с учётом префикса публикации', () => {
    expect(brandDetail).toContain("apiPath('/api/v1/public/catalog.pdf')")
    expect(brandsIndex).toContain("apiPath('/api/v1/public/catalog.pdf')")
    expect(brandDetail).not.toContain('href="/api/v1/public/catalog.pdf"')
  })

  it('держит визуальный язык Trade в отдельном неймспейсе', () => {
    expect(css).toContain('.brand-trade {')
    expect(css).toContain('--brand-bg: #f5f2eb;')
    expect(css).toContain('--brand-ink: #1b2a24;')
    expect(css).toContain('--brand-accent: #c65c3b;')
    expect(css).toContain('.brand-trade .brand-goods {')
    expect(css).toContain('.brand-trade .brand-card {')
    expect(css).toContain('@media (max-width: 1000px)')
  })
})
