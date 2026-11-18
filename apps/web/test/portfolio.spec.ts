import { describe, expect, it } from 'vitest'

import { PORTFOLIO_BRANDS, mergePortfolioStats } from '../utils/portfolio'

// Портфель импорта шире, чем состав каталога: в БД лежат только бренды с
// загруженными прайс-листами. Слияние должно подтянуть живые счётчики тем
// брендам портфеля, которые уже есть в каталоге, и не выдумывать их для
// остальных.
describe('mergePortfolioStats', () => {
  it('находит бренд по slug и отдаёт его счётчики', () => {
    const stats = mergePortfolioStats(PORTFOLIO_BRANDS, [
      { name: 'KEAZ', slug: 'keaz', seriesCount: 1, productsCount: 29 },
    ])

    expect(stats.get('keaz')).toEqual({ seriesCount: 1, productsCount: 29 })
    expect(stats.has('ekf')).toBe(false)
  })

  it('находит бренд по названию, если slug в каталоге другой', () => {
    const stats = mergePortfolioStats(PORTFOLIO_BRANDS, [
      { name: 'keaz', slug: 'konservativnyy-keaz', seriesCount: 2, productsCount: 140 },
    ])

    expect(stats.get('keaz')).toEqual({ seriesCount: 2, productsCount: 140 })
  })

  it('не путает бренды с похожим названием', () => {
    const stats = mergePortfolioStats(PORTFOLIO_BRANDS, [
      { name: 'EKF-PRO', slug: 'ekf-pro', seriesCount: 5, productsCount: 500 },
    ])

    expect(stats.size).toBe(0)
  })

  it('терпит бренд без счётчиков', () => {
    const stats = mergePortfolioStats(PORTFOLIO_BRANDS, [
      { name: 'KEAZ', slug: 'keaz' },
    ])

    expect(stats.get('keaz')).toEqual({ seriesCount: 0, productsCount: 0 })
  })

  it('на каждый бренд портфеля — не больше одной записи', () => {
    const stats = mergePortfolioStats(PORTFOLIO_BRANDS, [
      { name: 'KEAZ', slug: 'keaz', seriesCount: 1, productsCount: 29 },
      { name: 'keaz', slug: 'keaz-duplicate', seriesCount: 9, productsCount: 900 },
    ])

    expect(stats.size).toBe(1)
    expect(stats.get('keaz')).toEqual({ seriesCount: 1, productsCount: 29 })
  })

  it('пустой каталог — пустое слияние', () => {
    expect(mergePortfolioStats(PORTFOLIO_BRANDS, []).size).toBe(0)
  })
})

describe('портфель импорта', () => {
  it('содержит четыре бренда с уникальными slug', () => {
    expect(PORTFOLIO_BRANDS.map((brand) => brand.slug)).toEqual([
      'keaz',
      'rostockelectro',
      'uralomegaplast',
      'ekf',
    ])
  })

  it('у каждого бренда есть описание и официальный сайт', () => {
    for (const brand of PORTFOLIO_BRANDS) {
      expect(brand.about.length).toBeGreaterThan(0)
      expect(brand.site).toMatch(/^https:\/\//)
    }
  })

  it('файл логотипа есть только у проверенных брендов', () => {
    const withLogo = PORTFOLIO_BRANDS.filter((brand) => brand.logo).map((brand) => brand.logo)
    expect(withLogo).toEqual(['keaz.svg', 'rostockelectro.svg', 'uplast.png'])
  })
})
