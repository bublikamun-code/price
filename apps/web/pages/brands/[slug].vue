<script setup lang="ts">
// Публичная страница бренда (SITEMAP §5; §16 п.29): серии + номенклатура без цен.
// GET /api/v1/public/brands/{slug} и /api/v1/public/series/{slug}/products.
//
// Визуальный язык — стиль Trade, как у главной: палитра и типографика в
// assets/css/public-brand.css (неймспейс .brand-trade).
import type { PublicBrand, PublicBrandDetail, PublicSeriesProduct, PublicSeriesRef } from '~/types/api'
import { apiPath } from '~/utils/api-path'
import { PORTFOLIO_BRANDS } from '~/utils/portfolio'

const route = useRoute()
const slug = computed(() => String(route.params.slug ?? ''))

const { $api: fetchJson } = useNuxtApp()
const { photoUrl, onThumbError } = usePublicPhoto()

/** Сколько товаров показывать в сетке до нажатия «Показать ещё». */
const PAGE_STEP = 24
/** Размер страницы API: максимум, разрешённый эндпоинтом (per_page ≤ 200). */
const API_PAGE_SIZE = 200

interface SeriesWithProducts extends PublicSeriesRef {
  products: PublicSeriesProduct[]
  /** Всего позиций в серии по данным каталога. */
  total: number
  /** Сколько позиций уже загружено с сервера. */
  loaded: number
  /** Сколько позиций показываем в сетке (раскрытие по кнопке). */
  shown: number
  /** Идёт ли догрузка следующей страницы. */
  loadingMore: boolean
}

interface BrandDetail extends PublicBrandDetail {
  series: SeriesWithProducts[]
}

const { data: brand, status, error, refresh } = useAsyncData('public-brand', async () => {
  const raw = await fetchJson(`/api/v1/public/brands/${encodeURIComponent(slug.value)}`)
  const detail = unwrapData<PublicBrandDetail>(raw)
  const series = await Promise.all(
    (detail.series ?? []).map(async (s): Promise<SeriesWithProducts> => {
      const empty: SeriesWithProducts = {
        ...s,
        products: [],
        total: 0,
        loaded: 0,
        shown: PAGE_STEP,
        loadingMore: false,
      }
      try {
        const pr = await fetchJson(
          `/api/v1/public/series/${encodeURIComponent(s.slug)}/products?page=1&per_page=${API_PAGE_SIZE}`,
        )
        const payload = pr as { data?: PublicSeriesProduct[]; meta?: { total?: number } }
        const products = payload.data ?? []
        return {
          ...s,
          products,
          total: payload.meta?.total ?? products.length,
          loaded: products.length,
          shown: PAGE_STEP,
          loadingMore: false,
        }
      } catch {
        // Ошибка одной серии не должна ломать страницу целиком.
        return empty
      }
    }),
  )
  return { ...detail, series } as BrandDetail
}, { watch: [slug] })

if (getErrorStatus(error.value) === 404) {
  // message, а не statusMessage: h3 санитизирует кириллицу в HTTP reason phrase.
  throw createError({ statusCode: 404, message: 'Бренд не найден', fatal: true })
}

useSeoMeta({
  title: () => brand.value ? `${brand.value.name} — каталог серий и номенклатуры` : 'Бренд',
  description: () => brand.value
    ? `Каталог ${brand.value.name}: ${plural(brand.value.series.length, ['серия', 'серии', 'серий'])}, ${formatCount(brand.value.products_count ?? 0)} наименований с артикулами и фото. Персональные цены доступны после входа в личный кабинет.`
    : 'Каталог бренда: серии и номенклатура B2B-портала.',
  ogTitle: () => brand.value ? `${brand.value.name} — каталог серий и номенклатуры` : 'Каталог бренда',
  ogDescription: () => brand.value
    ? `Серии и номенклатура бренда ${brand.value.name}. Персональные цены — после входа в кабинет.`
    : 'Серии и номенклатура бренда на B2B-портале.',
  ogType: 'website',
})

// ---------------------------------------------------------------- поиск

/** Поиск по артикулу и названию — по уже загруженной выборке товаров. */
const query = ref('')

interface GoodsHit {
  series: SeriesWithProducts
  product: PublicSeriesProduct
}

const hits = computed<GoodsHit[]>(() => {
  const needle = query.value.trim().toLowerCase()
  if (!needle) return []
  const out: GoodsHit[] = []
  for (const series of brand.value?.series ?? []) {
    for (const product of series.products) {
      if (
        product.sku.toLowerCase().includes(needle)
        || product.name.toLowerCase().includes(needle)
      ) {
        out.push({ series, product })
      }
    }
  }
  return out
})

const searching = computed(() => query.value.trim().length > 0)

/**
 * Показать ещё товаров в серии: сначала раскрываются уже загруженные,
 * затем догружается следующая страница API.
 */
async function showMore(series: SeriesWithProducts): Promise<void> {
  if (series.shown < series.loaded) {
    series.shown += PAGE_STEP
    return
  }
  if (series.loaded >= series.total) return

  series.loadingMore = true
  try {
    const nextPage = Math.floor(series.loaded / API_PAGE_SIZE) + 1
    const pr = await fetchJson(
      `/api/v1/public/series/${encodeURIComponent(series.slug)}/products?page=${nextPage}&per_page=${API_PAGE_SIZE}`,
    )
    const payload = pr as { data?: PublicSeriesProduct[]; meta?: { total?: number } }
    const items = payload.data ?? []
    series.products = [...series.products, ...items]
    series.loaded = series.products.length
    series.total = payload.meta?.total ?? series.total
    series.shown += PAGE_STEP
  } catch {
    // Оставляем как есть: счётчик покажет, что показаны не все позиции.
  } finally {
    series.loadingMore = false
  }
}

function visibleProducts(series: SeriesWithProducts): PublicSeriesProduct[] {
  if (searching.value) return []
  return series.products.slice(0, series.shown)
}

function hasMore(series: SeriesWithProducts): boolean {
  return series.shown < series.total
}

// ---------------------------------------------------------------- прочее

/** Счётчики всего бренда по данным детальной карточки. */
const totals = computed(() => {
  const list = brand.value?.series ?? []
  const products = list.reduce((sum, series) => sum + (series.total || series.loaded), 0)
  // Позиции с фото — по загруженной выборке: показывает, насколько
  // наполнена витрина (у части позиций фото нет вовсе).
  const withPhoto = list.reduce(
    (sum, series) => sum + series.products.filter((product) => product.photo).length,
    0,
  )
  return {
    series: list.length,
    products,
    withPhoto,
  }
})

/** Бренд из портфеля импорта: описание, сайт, логотип. */
const portfolioItem = computed(() => {
  const current = brand.value
  if (!current) return undefined
  const bySlug = PORTFOLIO_BRANDS.find(
    (item) => item.slug.toLowerCase() === current.slug.toLowerCase(),
  )
  if (bySlug) return bySlug
  return PORTFOLIO_BRANDS.find(
    (item) => item.name.toLowerCase() === current.name.toLowerCase(),
  )
})

const leadText = computed(() => {
  if (portfolioItem.value?.about) {
    return `${portfolioItem.value.about}. Номенклатура открыта для просмотра: ниже серии, артикулы и фотографии.`
  }
  return 'Состав номенклатуры открыт для просмотра: ниже серии, артикулы и фотографии. Цены по договору — в кабинете.'
})

/** Ссылка на публичный PDF-каталог: URL собирается строкой, мимо ofetch. */
const catalogPdfUrl = computed(() => apiPath('/api/v1/public/catalog.pdf'))

/** Другие бренды — перелинковка для перехода по витрине. */
const { data: otherBrands } = useAsyncData('public-brands-other', async () => {
  const raw = await fetchJson('/api/v1/public/brands')
  const list = unwrapData<PublicBrand[]>(raw)
  return list.filter((item) => item.slug !== slug.value).slice(0, 6)
})

function formatCount(value: number): string {
  return new Intl.NumberFormat('ru-RU').format(value)
}

function initialOf(name: string): string {
  return name.charAt(0).toUpperCase()
}

function plural(n: number, forms: [string, string, string]): string {
  const mod10 = n % 10
  const mod100 = n % 100
  if (mod10 === 1 && mod100 !== 11) return `${n} ${forms[0]}`
  if (mod10 >= 2 && mod10 <= 4 && (mod100 < 12 || mod100 > 14)) return `${n} ${forms[1]}`
  return `${n} ${forms[2]}`
}
</script>

<template>
  <div class="brand-trade">
    <div class="brand-wrap">
      <!-- Хлебные крошки -->
      <nav aria-label="Хлебные крошки" class="brand-crumbs">
        <NuxtLink to="/">Главная</NuxtLink>
        <span aria-hidden="true">/</span>
        <NuxtLink to="/brands">Бренды</NuxtLink>
        <span aria-hidden="true">/</span>
        <span>{{ brand?.name ?? 'Бренд' }}</span>
      </nav>

      <!-- Загрузка -->
      <div v-if="status === 'pending'" class="brand-hero" aria-busy="true">
        <div>
          <div class="brand-eyebrow"><span class="brand-eyebrow-line" /> Бренд</div>
          <h1>Загружаем<br><em>каталог.</em></h1>
          <p class="brand-lead">Собираем серии и номенклатуру бренда.</p>
        </div>
        <div class="brand-hero-figure">
          <div class="brand-hero-figure--empty">Загрузка</div>
        </div>
      </div>

      <!-- Ошибка -->
      <UiErrorState
        v-else-if="error"
        class="mx-auto my-16 max-w-lg"
        title="Не удалось загрузить бренд"
        :description="getErrorMessage(error, 'Попробуйте позже', { nested: true })"
        @retry="refresh"
      />

      <!-- Пусто -->
      <div v-else-if="!brand || !brand.series.length" class="brand-empty my-16">
        <b>Бренд не найден</b>
        Возможно, каталог этого бренда ещё не опубликован.
        <div style="margin-top: 18px">
          <NuxtLink to="/brands" class="brand-btn brand-btn--primary">Все бренды</NuxtLink>
        </div>
      </div>

      <template v-else>
        <!-- Hero бренда -->
        <header class="brand-hero">
          <div>
            <div class="brand-eyebrow">
              <span class="brand-eyebrow-line" /> Каталог бренда
            </div>
            <h1>{{ brand.name }}</h1>
            <p class="brand-lead">{{ leadText }}</p>
            <div class="brand-hero-actions">
              <NuxtLink to="/login" class="brand-btn brand-btn--primary">Войти в кабинет <span>→</span></NuxtLink>
              <a
                v-if="portfolioItem?.site"
                class="brand-link"
                :href="portfolioItem.site"
                target="_blank"
                rel="noopener noreferrer"
              >
                Сайт бренда <span>↗</span>
              </a>
            </div>
          </div>

          <div class="brand-hero-figure">
            <img
              v-if="photoUrl(brand.photo)"
              :src="photoUrl(brand.photo) ?? ''"
              :alt="brand.name"
            >
            <div v-else class="brand-hero-figure--empty">{{ brand.name }}</div>
          </div>
        </header>

        <!-- Счётчики -->
        <section class="brand-stats" aria-label="Состав бренда">
          <div class="brand-stat">
            <b>{{ totals.series }}</b>
            <span>{{ plural(totals.series, ['серия', 'серии', 'серий']) }}<br>в каталоге</span>
          </div>
          <div class="brand-stat">
            <b>{{ formatCount(totals.products) }}</b>
            <span>позиций<br>в номенклатуре</span>
          </div>
          <div class="brand-stat">
            <b>{{ formatCount(totals.withPhoto) }}</b>
            <span>позиций<br>с фотографией</span>
          </div>
          <div class="brand-stat">
            <b>24/7</b>
            <span>доступ<br>из кабинета</span>
          </div>
        </section>
      </template>
    </div>

    <!-- Каталог номенклатуры -->
    <template v-if="brand && brand.series.length">
      <section class="brand-section brand-wrap" aria-labelledby="brand-goods-heading">
        <div class="brand-section-head">
          <div>
            <div class="brand-eyebrow">
              <span class="brand-eyebrow-line" /> Номенклатура
            </div>
            <h2 id="brand-goods-heading">Серии<br><em>и позиции.</em></h2>
          </div>
          <div class="brand-section-aside">
            <p>
              Найдите позицию по артикулу или названию. Цены, наличие и сроки поставки
              доступны в кабинете после входа.
            </p>
          </div>
        </div>

        <!-- Поиск -->
        <label class="brand-search">
          <Icon name="heroicons:magnifying-glass" class="size-5 shrink-0 text-ink-muted" aria-hidden="true" />
          <span class="sr-only">Поиск по номенклатуре</span>
          <input
            v-model="query"
            type="search"
            placeholder="Артикул или название товара"
            autocomplete="off"
          >
          <button v-if="query" type="button" class="brand-search-clear" @click="query = ''">Сброс</button>
        </label>
        <p class="brand-note" role="status">
          <template v-if="searching">
            Найдено позиций: <b>{{ hits.length }}</b>
          </template>
        </p>

        <!-- Навигация по сериям -->
        <nav v-if="!searching" class="brand-series-nav" aria-label="Серии бренда">
          <a
            v-for="s in brand.series"
            :key="s.id"
            :href="`#series-${s.slug}`"
          >
            {{ s.name }}
            <span>{{ s.total || s.loaded }}</span>
          </a>
        </nav>

        <!-- Результаты поиска -->
        <div v-if="searching" class="brand-goods">
          <article v-for="hit in hits" :key="`${hit.series.id}-${hit.product.sku}`" class="brand-good">
            <div
              class="brand-good__media"
              :class="{ 'brand-good__media--empty': !photoUrl(hit.product.photo_thumb) && !photoUrl(hit.product.photo) }"
            >
              <img
                v-if="photoUrl(hit.product.photo_thumb) || photoUrl(hit.product.photo)"
                :src="photoUrl(hit.product.photo_thumb) ?? photoUrl(hit.product.photo) ?? ''"
                :alt="hit.product.name"
                loading="lazy"
                @error="onThumbError($event, hit.product.photo)"
              >
              <template v-else>нет фото</template>
            </div>
            <div class="brand-good__body">
              <span class="brand-good__sku">{{ hit.product.sku }}</span>
              <p class="brand-good__name">{{ hit.product.name }}</p>
              <span class="brand-good__note">{{ hit.series.name }}</span>
            </div>
          </article>
        </div>

        <div v-if="searching && !hits.length" class="brand-empty">
          <b>Ничего не нашлось</b>
          По запросу «{{ query }}» позиций нет. Проверьте артикул или посмотрите все серии.
        </div>

        <!-- Серии -->
        <template v-else>
          <section
            v-for="s in brand.series"
            :id="`series-${s.slug}`"
            :key="s.id"
            class="brand-series"
          >
            <div class="brand-series__head">
              <div class="brand-series__media" :class="{ 'brand-series__media--empty': !photoUrl(s.photo_thumb) }">
                <img
                  v-if="photoUrl(s.photo_thumb)"
                  :src="photoUrl(s.photo_thumb) ?? ''"
                  :alt="s.name"
                  loading="lazy"
                >
                <template v-else>{{ initialOf(s.name) }}</template>
              </div>
              <div>
                <h2 class="brand-series__title">{{ s.name }}</h2>
                <p class="brand-series__meta">
                  {{ s.total || s.loaded ? plural(s.total || s.loaded, ['позиция', 'позиции', 'позиций']) : 'Номенклатура уточняется' }}
                </p>
              </div>
            </div>

            <div v-if="visibleProducts(s).length" class="brand-goods">
              <article v-for="p in visibleProducts(s)" :key="p.sku" class="brand-good">
                <div
                  class="brand-good__media"
                  :class="{ 'brand-good__media--empty': !photoUrl(p.photo_thumb) && !photoUrl(p.photo) }"
                >
                  <img
                    v-if="photoUrl(p.photo_thumb) || photoUrl(p.photo)"
                    :src="photoUrl(p.photo_thumb) ?? photoUrl(p.photo) ?? ''"
                    :alt="p.name"
                    loading="lazy"
                    @error="onThumbError($event, p.photo)"
                  >
                  <template v-else>нет фото</template>
                </div>
                <div class="brand-good__body">
                  <span class="brand-good__sku">{{ p.sku }}</span>
                  <p class="brand-good__name">{{ p.name }}</p>
                  <span class="brand-good__note">Цена — после входа</span>
                </div>
              </article>
            </div>

            <p v-else class="brand-empty">
              Товары этой серии скоро появятся в каталоге.
            </p>

            <div v-if="hasMore(s)" class="brand-more">
              <span>
                Показано {{ Math.min(s.shown, s.total) }} из {{ s.total }}
              </span>
              <button
                type="button"
                class="brand-btn"
                :disabled="s.loadingMore"
                @click="showMore(s)"
              >
                {{ s.loadingMore ? 'Загружаем…' : 'Показать ещё' }}
              </button>
            </div>
          </section>
        </template>
      </section>

      <!-- Другие бренды -->
      <section v-if="otherBrands?.length" class="brand-section brand-section--tight brand-wrap">
        <div class="brand-section-head">
          <div>
            <div class="brand-eyebrow">
              <span class="brand-eyebrow-line" /> Продолжить
            </div>
            <h2>Другие<br><em>бренды.</em></h2>
          </div>
          <div class="brand-section-aside">
            <NuxtLink to="/brands" class="brand-link">Все бренды <span>↗</span></NuxtLink>
          </div>
        </div>

        <div class="brand-grid">
          <NuxtLink
            v-for="b in otherBrands"
            :key="b.id"
            :to="`/brands/${encodeURIComponent(b.slug)}`"
            class="brand-card"
          >
            <div class="brand-card__media" :class="{ 'brand-card__media--empty': !photoUrl(b.photo) }">
              <img v-if="photoUrl(b.photo)" :src="photoUrl(b.photo) ?? ''" :alt="b.name" loading="lazy">
              <template v-else>{{ initialOf(b.name) }}</template>
            </div>
            <div class="brand-card__body">
              <h3 class="brand-card__title">{{ b.name }}</h3>
              <div class="brand-card__meta">
                <span class="brand-chip">{{ b.series_count ?? 0 }} серий</span>
                <span class="brand-chip">{{ formatCount(b.products_count ?? 0) }} позиций</span>
              </div>
            </div>
          </NuxtLink>
        </div>
      </section>
    </template>

    <!-- CTA -->
    <section v-if="brand && brand.series.length" class="brand-cta">
      <div class="brand-wrap brand-cta__inner">
        <div>
          <h2>Цены доступны после входа</h2>
          <p>
            Персональный прайс по вашему договору, остатки, корзина и оформление заявки —
            в кабинете компании. Состав номенклатуры можно скачать и PDF-каталогом.
          </p>
        </div>
        <div class="brand-cta__actions">
          <NuxtLink to="/login" class="brand-btn brand-btn--primary">Войти в кабинет <span>→</span></NuxtLink>
          <a class="brand-btn brand-btn--ghost" :href="catalogPdfUrl" download>Скачать каталог PDF</a>
        </div>
      </div>
    </section>
  </div>
</template>
