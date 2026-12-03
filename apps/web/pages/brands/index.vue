<script setup lang="ts">
// Публичная SEO-витрина брендов (SITEMAP §5; §16 п.29). Без цен/остатков/ПДн.
// GET /api/v1/public/brands — ответ в конверте {data: …} (§6).
//
// Визуальный язык — стиль Trade, как у главной: палитра и типографика в
// assets/css/public-brand.css (неймспейс .brand-trade).
import type { PublicBrand } from '~/types/api'
import { apiPath } from '~/utils/api-path'
import { PORTFOLIO_BRANDS } from '~/utils/portfolio'

useSeoMeta({
  title: 'Каталоги брендов',
  description: 'Открытые каталоги брендов: серии и номенклатура каждого бренда. Персональные цены по договору доступны после входа в личный кабинет.',
  ogTitle: 'Каталоги брендов',
  ogDescription: 'Серии и номенклатура брендов B2B-портала. Персональные цены — после входа в личный кабинет.',
  ogType: 'website',
})

const { $api: fetchJson } = useNuxtApp()
const { photoUrl, onThumbError } = usePublicPhoto()

const { data: brands, status, error, refresh } = useAsyncData('public-brands', async () =>
  unwrapData<PublicBrand[]>(await fetchJson('/api/v1/public/brands')),
)

/** Поиск по названию бренда. */
const query = ref('')

const filtered = computed(() => {
  const list = brands.value ?? []
  const needle = query.value.trim().toLowerCase()
  if (!needle) return list
  return list.filter((brand) => brand.name.toLowerCase().includes(needle))
})

/** Сводные счётчики по всему открытому каталогу. */
const totals = computed(() => {
  const list = brands.value ?? []
  return {
    brands: list.length,
    series: list.reduce((sum, brand) => sum + (brand.series_count ?? 0), 0),
    products: list.reduce((sum, brand) => sum + (brand.products_count ?? 0), 0),
  }
})

/**
 * Бренды из портфеля импорта: у них есть описание, официальный сайт и логотип.
 * Портфель шире каталога, поэтому сопоставление идёт по slug, а по названию —
 * запасным путём (как в mergePortfolioStats).
 */
const portfolioBySlug = computed(() => {
  const map = new Map<string, (typeof PORTFOLIO_BRANDS)[number]>()
  for (const item of PORTFOLIO_BRANDS) map.set(item.slug.toLowerCase(), item)
  return map
})

function portfolioOf(brand: PublicBrand): (typeof PORTFOLIO_BRANDS)[number] | undefined {
  return portfolioBySlug.value.get(brand.slug.toLowerCase())
}

function formatCount(value: number): string {
  return new Intl.NumberFormat('ru-RU').format(value)
}

function initialOf(name: string): string {
  return name.charAt(0).toUpperCase()
}

/**
 * Ссылка на публичный PDF-каталог.
 * URL собирается строкой и уходит в браузер напрямую (обычная <a download>),
 * мимо ofetch — значит, базовый путь публикации (/price) в него не
 * подставляется. Без apiPath ссылка вела бы в корень домена (404).
 */
const catalogPdfUrl = computed(() => apiPath('/api/v1/public/catalog.pdf'))

/**
 * Коллаж для hero: до четырёх брендов с фото. Пустая витрина без фото —
 * тёмная плашка с цифрами состава (см. brand-hero-figure--empty).
 */
const heroPhotos = computed(() => {
  const list = brands.value ?? []
  const out: { brand: PublicBrand; photo: string }[] = []
  for (const brand of list) {
    const photo = photoUrl(brand.photo)
    if (!photo) continue
    out.push({ brand, photo })
    if (out.length === 4) break
  }
  return out
})
</script>

<template>
  <div class="brand-trade">
    <div class="brand-wrap">
      <!-- Хлебные крошки -->
      <nav aria-label="Хлебные крошки" class="brand-crumbs">
        <NuxtLink to="/">Главная</NuxtLink>
        <span aria-hidden="true">/</span>
        <span>Бренды</span>
      </nav>

      <!-- Hero -->
      <header class="brand-hero">
        <div>
          <div class="brand-eyebrow">
            <span class="brand-eyebrow-line" /> Публичный каталог
          </div>
          <h1>Каталоги<br><em>брендов.</em></h1>
          <p class="brand-lead">
            Состав склада открыт: по каждому бренду видны серии и номенклатура с артикулами.
            Цены, остатки и оформление заявок — в кабинете, по вашему договору.
          </p>
          <div class="brand-hero-actions">
            <NuxtLink to="/login" class="brand-btn brand-btn--primary">Войти в кабинет <span>→</span></NuxtLink>
            <a class="brand-link" href="#brand-catalog">Смотреть каталоги <span>↓</span></a>
          </div>
        </div>

        <div class="brand-hero-figure">
          <div v-if="status === 'pending'" class="brand-hero-figure--empty">Загружаем состав каталога</div>
          <div v-else-if="heroPhotos.length" class="brand-collage">
            <div v-for="item in heroPhotos" :key="item.brand.id" class="brand-collage__cell">
              <img :src="item.photo" :alt="item.brand.name" loading="lazy">
              <span>{{ item.brand.name }}</span>
            </div>
          </div>
          <div v-else class="brand-hero-figure--empty">
            {{ totals.brands }} {{ totals.brands === 1 ? 'бренд' : 'брендов' }} · {{ formatCount(totals.products) }} позиций
          </div>
        </div>
      </header>

      <!-- Счётчики -->
      <section class="brand-stats" aria-label="Состав открытого каталога">
        <div class="brand-stat">
          <b>{{ totals.brands }}</b>
          <span>брендов<br>в каталоге</span>
        </div>
        <div class="brand-stat">
          <b>{{ formatCount(totals.series) }}</b>
          <span>серий<br>с номенклатурой</span>
        </div>
        <div class="brand-stat">
          <b>{{ formatCount(totals.products) }}</b>
          <span>позиций<br>в номенклатуре</span>
        </div>
        <div class="brand-stat">
          <b>24/7</b>
          <span>доступ<br>из кабинета</span>
        </div>
      </section>
    </div>

    <!-- Каталог брендов -->
    <section id="brand-catalog" class="brand-section brand-wrap" aria-labelledby="brand-catalog-heading">
      <div class="brand-section-head">
        <div>
          <div class="brand-eyebrow">
            <span class="brand-eyebrow-line" /> Открытый состав
          </div>
          <h2 id="brand-catalog-heading">Выберите<br><em>бренд.</em></h2>
        </div>
        <div class="brand-section-aside">
          <p>
            Внутри каждой карточки — серии и номенклатура: артикулы, наименования и фотографии.
            Цены не показываем: они персональные и выдаются после входа.
          </p>
        </div>
      </div>

      <!-- Загрузка -->
      <div v-if="status === 'pending'" class="brand-grid" aria-busy="true">
        <div v-for="i in 6" :key="i" class="brand-card">
          <div class="brand-card__media brand-card__media--empty">…</div>
          <div class="brand-card__body">
            <div class="brand-card__title">Загружаем</div>
            <div class="brand-card__text">Название и состав бренда появятся здесь.</div>
          </div>
        </div>
      </div>

      <!-- Ошибка -->
      <UiErrorState
        v-else-if="error"
        class="mx-auto max-w-lg"
        title="Не удалось загрузить каталоги"
        :description="getErrorMessage(error, 'Проверьте соединение и повторите попытку.', { nested: true })"
        @retry="refresh"
      />

      <!-- Пусто -->
      <div v-else-if="!brands?.length" class="brand-empty">
        <b>Скоро здесь появятся каталоги</b>
        Мы уже готовим витрину — загляните позже.
      </div>

      <template v-else>
        <!-- Поиск -->
        <div class="brand-section--tight">
          <label class="brand-search">
            <Icon name="heroicons:magnifying-glass" class="size-5 shrink-0 text-ink-muted" aria-hidden="true" />
            <span class="sr-only">Поиск по брендам</span>
            <input
              v-model="query"
              type="search"
              placeholder="Найти бренд по названию"
              autocomplete="off"
            >
            <button v-if="query" type="button" class="brand-search-clear" @click="query = ''">Сброс</button>
          </label>
          <p class="brand-note" role="status">
            <template v-if="query">
              Найдено брендов: <b>{{ filtered.length }}</b> из {{ brands.length }}
            </template>
          </p>
        </div>

        <!-- Плитки брендов -->
        <div v-if="filtered.length" class="brand-grid">
          <NuxtLink
            v-for="b in filtered"
            :key="b.id"
            :to="`/brands/${encodeURIComponent(b.slug)}`"
            class="brand-card"
          >
            <div
              class="brand-card__media"
              :class="{ 'brand-card__media--empty': !photoUrl(b.photo_thumb) && !photoUrl(b.photo) }"
            >
              <img
                v-if="photoUrl(b.photo_thumb) || photoUrl(b.photo)"
                :src="photoUrl(b.photo_thumb) ?? photoUrl(b.photo) ?? ''"
                :alt="b.name"
                loading="lazy"
                @error="onThumbError($event, b.photo)"
              >
              <template v-else>{{ initialOf(b.name) }}</template>
            </div>

            <div class="brand-card__body">
              <h3 class="brand-card__title">{{ b.name }}</h3>
              <p class="brand-card__text">
                {{ portfolioOf(b)?.about ?? 'Номенклатура бренда: серии, артикулы и характеристики — в открытом доступе.' }}
              </p>
              <div class="brand-card__meta">
                <span class="brand-chip">{{ b.series_count ?? 0 }} серий</span>
                <span class="brand-chip">{{ formatCount(b.products_count ?? 0) }} позиций</span>
                <span v-if="portfolioOf(b)?.logo" class="brand-chip brand-chip--accent">в портфеле импорта</span>
              </div>
              <div class="brand-card__foot">
                <span>Открыть каталог</span>
                <b aria-hidden="true">↗</b>
              </div>
            </div>
          </NuxtLink>
        </div>

        <!-- Пустой результат поиска -->
        <div v-else class="brand-empty">
          <b>Ничего не нашлось</b>
          По запросу «{{ query }}» брендов нет. Попробуйте другое название или посмотрите все каталоги.
        </div>
      </template>
    </section>

    <!-- О каталогах -->
    <section class="brand-section brand-section--tight brand-wrap">
      <h2 class="brand-eyebrow" style="margin-bottom: 14px">
        <span class="brand-eyebrow-line" /> О каталогах
      </h2>
      <p class="brand-note">
        Мы публикуем состав каталогов открыто: по каждому бренду доступны серии, наименования,
        артикулы и фотографии номенклатуры. <b>Персональные цены со скидками по вашему договору,
        остатки и оформление заявок</b> доступны после входа в личный кабинет — данные выдаёт
        ваш персональный менеджер.
      </p>
    </section>

    <!-- CTA -->
    <section class="brand-cta">
      <div class="brand-wrap brand-cta__inner">
        <div>
          <h2>Войдите, чтобы увидеть цены</h2>
          <p>Персональный прайс по вашему договору, остатки, корзина и заявки — в кабинете компании.</p>
        </div>
        <div class="brand-cta__actions">
          <NuxtLink to="/login" class="brand-btn brand-btn--primary">Войти в кабинет <span>→</span></NuxtLink>
          <a class="brand-btn brand-btn--ghost" :href="catalogPdfUrl" download>Скачать каталог PDF</a>
        </div>
      </div>
    </section>
  </div>
</template>
