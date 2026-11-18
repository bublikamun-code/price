/**
 * Портфель импортируемых брендов для публичной главной.
 *
 * Это НЕ состав каталога: в каталоге (БД) лежат только бренды, для которых
 * загружены прайс-листы, а портфель шире — он отражает, что мы импортируем.
 * Поэтому портфель живёт здесь, а не в таблице brands: добавление бренда в
 * портфель не должно публиковать пустую витрину.
 *
 * Счётчики серий/позиций подтягиваются из публичного API для тех брендов,
 * которые уже есть в каталоге (см. mergePortfolioStats).
 *
 * Логотипы лежат в apps/web/public/brands/ и отдаются статикой: файлы взяты
 * с официальных сайтов брендов, перед публикацией их стоит проверить на
 * допустимость использования на партнёрской витрине.
 */
export interface PortfolioBrand {
  /** Название бренда как показываем клиенту. */
  name: string
  /** Ключ сопоставления с брендом из публичного API (slug). */
  slug: string
  /** Надпись в «плитке» логотипа, если файла логотипа нет. */
  mark: string
  /** Короткое описание ассортимента. */
  about: string
  /** Официальный сайт бренда. */
  site?: string
  /** Файл логотипа в /public/brands (без префикса /brands). */
  logo?: string
}

export const PORTFOLIO_BRANDS: readonly PortfolioBrand[] = [
  {
    name: 'KEAZ',
    slug: 'keaz',
    mark: 'KEAZ',
    about: 'Аппаратура защиты, корпуса и автоматика',
    site: 'https://keaz.ru',
    logo: 'keaz.svg',
  },
  {
    name: 'RostockElectro',
    slug: 'rostockelectro',
    mark: 'Rostock\nElectro',
    about: 'Электромонтажные изделия и кабельная продукция',
    site: 'https://rostokelectro.ru',
    logo: 'rostockelectro.svg',
  },
  {
    name: 'УралОмегаПласт',
    slug: 'uralomegaplast',
    mark: 'УралОмега\nПласт',
    about: 'Полимерные трубы и профили · uplast.ru',
    site: 'https://uplast.ru',
    logo: 'uplast.png',
  },
  {
    name: 'EKF',
    slug: 'ekf',
    mark: 'EKF',
    about: 'Электротехника, автоматика и защита',
    site: 'https://ekf.ru',
  },
]

export interface PortfolioStats {
  seriesCount: number
  productsCount: number
}

/**
 * Сопоставляет портфель с данными каталога: находит бренд по slug (fallback —
 * по названию без учёта регистра) и возвращает его счётчики, если бренд
 * уже загружен в каталог.
 */
export function mergePortfolioStats(
  portfolio: readonly PortfolioBrand[],
  catalogBrands: readonly {
    name: string
    slug: string
    seriesCount?: number
    productsCount?: number
  }[],
): Map<string, PortfolioStats> {
  const bySlug = new Map(catalogBrands.map((brand) => [brand.slug.toLowerCase(), brand]))
  const byName = new Map(catalogBrands.map((brand) => [brand.name.toLowerCase(), brand]))

  const result = new Map<string, PortfolioStats>()
  for (const item of portfolio) {
    const match = bySlug.get(item.slug.toLowerCase()) ?? byName.get(item.name.toLowerCase())
    if (match) {
      result.set(item.slug, {
        seriesCount: match.seriesCount ?? 0,
        productsCount: match.productsCount ?? 0,
      })
    }
  }
  return result
}
