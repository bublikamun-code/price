<script setup lang="ts">
import { COMPANY_NAME } from '~/utils/site'
import { PORTFOLIO_BRANDS, mergePortfolioStats } from '~/utils/portfolio'

interface ShowcaseBrand {
  name: string
  slug: string
  seriesCount: number
  productsCount: number
}

const FAQ_ITEMS = [
  {
    question: 'Нужно ли платить за доступ к кабинету?',
    answer: 'Нет. Доступ выдаётся по договору с менеджером и бесплатен для компании клиента. Логин и временный пароль приходят на контактный e-mail.',
  },
  {
    question: 'Как формируются мои цены?',
    answer: 'Прайс-лист импортируется в портал, а к нему применяется ваша персональная скидка по договору. Вы видите свою цену у каждого товара сразу после входа — общих цен и «витринных наценок» на портале нет.',
  },
  {
    question: 'Посмотреть каталог можно без регистрации?',
    answer: 'Да. Номенклатура, характеристики и состав склада открыты всем. Цены, корзина и оформление заявок — после входа в кабинет.',
  },
  {
    question: 'Как быстро подтверждается заявка?',
    answer: 'Заявка сразу попадает менеджеру в кабинет со всеми позициями и комментарием. Вы меняете статусы в реальном времени — без звонков для уточнения деталей.',
  },
] as const

const CABINET_TILES = [
  {
    num: '01',
    title: 'Персональные цены',
    text: 'Прайс вашей компании с учётом скидки по договору. Общих и витринных цен в кабинете нет.',
    meta: 'Договор · скидка · история цены',
  },
  {
    num: '02',
    title: 'Корзина и заявка',
    text: 'Собираете позиции в корзину и отправляете заявку одним действием — с комментарием менеджеру.',
    meta: 'Прайс → корзина → заявка',
  },
  {
    num: '03',
    title: 'Статусы онлайн',
    text: 'Менеджер ведёт заявку, статус виден в кабинете. Уточнения — в чате, а не по телефону.',
    meta: 'Обновление статуса сразу',
  },
  {
    num: '04',
    title: 'История и документы',
    text: 'Прошлые заказы, спецификации и закрывающие документы хранятся в кабинете компании.',
    meta: 'Заказы · спецификации · счета',
  },
  {
    num: '05',
    title: 'Избранное',
    text: 'Откладываете номенклатуру и возвращаетесь к ней на следующей закупке без поиска заново.',
    meta: 'Сохранённые позиции',
  },
  {
    num: '06',
    title: 'Уведомления',
    text: 'Сообщения о скидках, поступлении товара и смене статуса приходят в Telegram и в кабинет.',
    meta: 'Email · Telegram',
  },
] as const

/* Пример интерфейса кабинета на первом экране: показываем, как выглядит
   рабочее место закупщика. Данные условные — это макет, а не реальная заявка. */
const CABINET_ORDERS = [
  {
    id: 'Заявка №24-118',
    meta: 'KEAZ · Автоматика · 24 позиции',
    status: 'В работе',
    statusClass: 'cab-chip--work',
    sum: '12 400 ₽',
  },
  {
    id: 'Заявка №24-117',
    meta: 'RostockElectro · Кабель · 8 позиций',
    status: 'Согласование',
    statusClass: 'cab-chip--new',
    sum: '31 180 ₽',
  },
  {
    id: 'Заявка №24-116',
    meta: 'УралОмегаПласт · Труба ПП · 40 позиций',
    status: 'Отгружено',
    statusClass: 'cab-chip--done',
    sum: '41 900 ₽',
  },
] as const

const pageOrigin = useRequestURL().origin
const pageUrl = `${pageOrigin}/`

useHead({
  title: 'Кабинет закупщика — персональные цены, заявки и статусы онлайн',
  titleTemplate: '%s',
  link: [{ rel: 'canonical', href: pageUrl }],
  script: [
    {
      type: 'application/ld+json',
      innerHTML: JSON.stringify([
        {
          '@context': 'https://schema.org',
          '@type': 'Organization',
          name: COMPANY_NAME,
          url: pageOrigin,
        },
        {
          '@context': 'https://schema.org',
          '@type': 'WebSite',
          name: 'PricePortal',
          url: pageOrigin,
          inLanguage: 'ru',
        },
        {
          '@context': 'https://schema.org',
          '@type': 'FAQPage',
          mainEntity: FAQ_ITEMS.map((item) => ({
            '@type': 'Question',
            name: item.question,
            acceptedAnswer: { '@type': 'Answer', text: item.answer },
          })),
        },
      ]),
    },
  ],
})

useSeoMeta({
  description:
    'Кабинет закупщика: персональные цены по договору, номенклатура KEAZ и других импортируемых брендов, заявки и статусы онлайн. Работаем с юридическими лицами и ИП.',
  ogTitle: 'PricePortal — кабинет закупщика: цены, заявки и статусы',
  ogDescription:
    'Персональный прайс по договору, открытая номенклатура и заявки онлайн. Каталог открыт, цены и статусы — в личном кабинете.',
  ogType: 'website',
  ogUrl: pageUrl,
  ogImage: `${pageOrigin}/og-landing.png`,
  ogImageWidth: 1200,
  ogImageHeight: 630,
  twitterCard: 'summary_large_image',
})

const auth = useAuth()
const { isAuthenticated, isManager } = storeToRefs(auth)
const { request } = useApi()

const showContactModal = ref(false)
const showcaseLoading = ref(true)
const showcaseFailed = ref(false)
const showcaseBrands = ref<ShowcaseBrand[]>([])

const primaryCatalogPath = computed(() => {
  if (isManager.value) return '/manager'
  if (isAuthenticated.value) return '/catalog'
  return '/brands'
})

const accountPath = computed(() => {
  if (isManager.value) return '/manager'
  if (isAuthenticated.value) return '/dashboard'
  return '/login'
})

/** Портфель импорта + живые счётчики каталога для тех брендов, что уже загружены. */
const portfolio = computed(() => {
  const stats = mergePortfolioStats(PORTFOLIO_BRANDS, showcaseBrands.value)
  return PORTFOLIO_BRANDS.map((item) => {
    const counters = stats.get(item.slug)
    return {
      ...item,
      inCatalog: Boolean(counters),
      seriesCount: counters?.seriesCount ?? 0,
      productsCount: counters?.productsCount ?? 0,
    }
  })
})

const catalogStats = computed(() => ({
  brands: portfolio.value.filter((brand) => brand.inCatalog).length,
  series: showcaseBrands.value.reduce((total, brand) => total + brand.seriesCount, 0),
  products: showcaseBrands.value.reduce((total, brand) => total + brand.productsCount, 0),
}))

function formatCount(value: number): string {
  return new Intl.NumberFormat('ru-RU').format(value)
}

// Логотипы лежат в apps/web/public/brands и отдаются статикой Nuxt, поэтому
// путь собирается с базовым префиксом публикации ('/price' на боевом стенде).
const appBase = useRuntimeConfig().app.baseURL.replace(/\/+$/, '')

function brandLogoUrl(logo: string): string {
  return `${appBase}/brands/${logo}`
}

function brandHost(site?: string): string {
  if (!site) return ''
  return site.replace(/^https?:\/\//, '').replace(/\/$/, '')
}

async function loadShowcase() {
  try {
    const response = await request<{
      data: { name: string; slug: string; series_count: number; products_count: number }[]
    }>('/api/v1/public/brands')
    showcaseBrands.value = response.data.map((brand) => ({
      name: brand.name,
      slug: brand.slug,
      seriesCount: brand.series_count,
      productsCount: brand.products_count,
    }))
  } catch {
    showcaseFailed.value = true
  } finally {
    showcaseLoading.value = false
  }
}

onMounted(() => {
  void loadShowcase()
})
</script>

<template>
  <div class="landing-trade">
    <section class="hero section-wrap">
      <div class="hero-copy">
        <div class="eyebrow"><span class="eyebrow-line" /> B2B-портал · кабинет компании</div>
        <h1>Кабинет<br><em>закупщика.</em></h1>
        <p class="hero-lead">
          Персональные цены по договору, номенклатура, заявки и статусы — в одном рабочем месте. Без витринных цен и переписки в почте.
        </p>
        <div class="hero-actions">
          <NuxtLink :to="accountPath" class="button button--primary">{{ isAuthenticated ? 'Перейти в кабинет' : 'Войти в кабинет' }} <span>→</span></NuxtLink>
          <a class="text-link" href="#company">Как работаем <span>↓</span></a>
        </div>
        <div class="hero-note">
          <span class="pulse" />
          <template v-if="showcaseLoading">Загружаем актуальный состав каталога</template>
          <template v-else-if="catalogStats.products">{{ formatCount(catalogStats.products) }} позиций в открытом каталоге · цены — после входа</template>
          <template v-else-if="showcaseFailed">Каталог временно недоступен — покажите номенклатуру в разделе «Каталог»</template>
          <template v-else>Номенклатура открыта, цены — после входа</template>
        </div>
      </div>

      <div class="cab-panel" aria-label="Пример интерфейса личного кабинета">
        <div class="cab-bar">
          <span class="cab-bar__dot" />
          <b>Кабинет</b>
          <span>Ваша компания</span>
          <span class="cab-bar__right">
            <span>Договор №44-А</span>
            <span>Доступ активен</span>
          </span>
        </div>
        <div class="cab-tabs">
          <span class="cab-tab is-active">Заявки <b>3</b></span>
          <span class="cab-tab">Прайс по договору</span>
          <span class="cab-tab">Корзина <b>12</b></span>
          <span class="cab-tab">Документы</span>
        </div>
        <div class="cab-body">
          <div class="cab-orders">
            <div v-for="order in CABINET_ORDERS" :key="order.id" class="cab-order">
              <div>
                <b>{{ order.id }}</b>
                <small>{{ order.meta }}</small>
              </div>
              <span class="cab-chip" :class="order.statusClass">{{ order.status }}</span>
              <span class="cab-sum">{{ order.sum }}</span>
            </div>
          </div>
          <div class="cab-price">Цены <b>по вашему договору</b></div>
        </div>
        <div class="cab-foot"><span>Пример интерфейса · данные условные</span><span>↗ 24/7</span></div>
      </div>
    </section>

    <section class="signal-bar" aria-label="Возможности кабинета">
      <div class="signal-item"><span class="signal-icon">01</span><b>Личный кабинет</b><small>Прайс, заявки и статусы вместе</small></div>
      <div class="signal-item"><span class="signal-icon">02</span><b>Персональные цены</b><small>По договору, без витрины</small></div>
      <div class="signal-item"><span class="signal-icon">03</span><b>Заявка онлайн</b><small>Без ручного переноса</small></div>
      <div class="signal-item"><span class="signal-icon">04</span><b>Статусы в реальном времени</b><small>Контроль текущей заявки</small></div>
    </section>

    <section class="inside-section section-wrap" aria-labelledby="inside-heading">
      <div class="section-heading">
        <div>
          <div class="eyebrow"><span class="eyebrow-line" /> Внутри кабинета</div>
          <h2 id="inside-heading">Всё, что нужно<br><em>для закупки.</em></h2>
        </div>
        <div class="section-aside">
          <p>После входа вы работаете не с сайтом, а со своим рабочим столом закупщика: цены, корзина, заявки и документы.</p>
        </div>
      </div>

      <div class="inside-grid">
        <article v-for="tile in CABINET_TILES" :key="tile.num" class="inside-tile">
          <span>{{ tile.num }}</span>
          <h3>{{ tile.title }}</h3>
          <p>{{ tile.text }}</p>
          <small>{{ tile.meta }}</small>
        </article>
      </div>
    </section>

    <section class="portfolio-section section-wrap" aria-labelledby="portfolio-heading">
      <div class="section-heading">
        <div>
          <div class="eyebrow"><span class="eyebrow-line" /> Портфель импорта</div>
          <h2 id="portfolio-heading">Бренды, которые<br><em>мы импортируем.</em></h2>
        </div>
        <div class="section-aside">
          <p>Номенклатура каждого бренда открыта для просмотра. Цены появляются в кабинете после согласования договора.</p>
          <NuxtLink to="/brands" class="text-link">Открыть каталог <span>↗</span></NuxtLink>
        </div>
      </div>

      <div class="portfolio-grid">
        <article v-for="brand in portfolio" :key="brand.slug" class="portfolio-card">
          <div class="portfolio-card__mark">
            <img v-if="brand.logo" :src="brandLogoUrl(brand.logo)" :alt="brand.name" loading="lazy">
            <template v-else>{{ brand.mark }}</template>
          </div>
          <h3>{{ brand.name }}</h3>
          <p>{{ brand.about }}</p>
          <div class="portfolio-card__meta">
            <span v-if="brand.inCatalog">{{ brand.seriesCount }} серий · {{ formatCount(brand.productsCount) }} поз.</span>
            <span v-else>Импорт</span>
            <span class="portfolio-card__chip" :class="{ 'portfolio-card__chip--muted': !brand.inCatalog }">
              {{ brand.inCatalog ? 'В каталоге' : 'В портфеле' }}
            </span>
          </div>
          <div class="portfolio-card__links">
            <NuxtLink
              v-if="brand.inCatalog"
              :to="`/brands/${encodeURIComponent(brand.slug)}`"
              class="portfolio-card__link"
            >Номенклатура <span>→</span></NuxtLink>
            <a
              v-if="brand.site"
              :href="brand.site"
              class="portfolio-card__link portfolio-card__link--site"
              target="_blank"
              rel="noopener noreferrer"
            >{{ brandHost(brand.site) }} <span>↗</span></a>
          </div>
        </article>
      </div>
    </section>

    <section class="delivery-section" aria-labelledby="delivery-heading">
      <div class="section-wrap delivery-grid">
        <div class="delivery-title">
          <div class="eyebrow eyebrow--light"><span class="eyebrow-line" /> От заявки до заказа</div>
          <h2 id="delivery-heading">Один маршрут.<br><em>Без потери контекста.</em></h2>
        </div>
        <div class="delivery-steps">
          <article class="delivery-step">
            <span>01</span><div><h3>Оставляете заявку</h3><p>Передаёте менеджеру компанию, контакт и комментарий через публичную форму.</p></div><b>Онлайн</b>
          </article>
          <article class="delivery-step">
            <span>02</span><div><h3>Получаете доступ</h3><p>Менеджер создаёт учётную запись и настраивает ваши коммерческие условия.</p></div><b>Менеджер</b>
          </article>
          <article class="delivery-step">
            <span>03</span><div><h3>Работаете в кабинете</h3><p>Прайс, корзина, заявка и её актуальный статус собраны в одном месте.</p></div><b>Кабинет</b>
          </article>
        </div>
      </div>
    </section>

    <section id="company" class="company-section section-wrap" aria-labelledby="company-heading">
      <div class="company-quote">
        <span class="quote-mark" aria-hidden="true">“</span>
        <blockquote id="company-heading">В прайсе остаются позиции, условия и следующий шаг. Всё остальное — между вами и менеджером.</blockquote>
        <div class="quote-author">
          <span class="avatar">PW</span>
          <div><b>{{ COMPANY_NAME }}</b><small>оптовый контур закупок</small></div>
        </div>
      </div>
      <div class="company-facts" aria-label="Показатели каталога">
        <div><strong>{{ portfolio.length }}</strong><span>брендов<br>в портфеле импорта</span></div>
        <div><strong>{{ formatCount(catalogStats.series) }}</strong><span>серий<br>в открытом каталоге</span></div>
        <div><strong>{{ formatCount(catalogStats.products) }}</strong><span>позиций<br>в номенклатуре</span></div>
        <div><strong>24/7</strong><span>доступ<br>из кабинета</span></div>
      </div>

      <div class="faq-block" aria-labelledby="faq-heading">
        <div>
          <span class="eyebrow"><span class="eyebrow-line" /> До начала работы</span>
          <h3 id="faq-heading">Частые вопросы</h3>
        </div>
        <div class="faq-list">
          <details v-for="item in FAQ_ITEMS" :key="item.question" class="faq-item">
            <summary>{{ item.question }} <span>＋</span></summary>
            <p>{{ item.answer }}</p>
          </details>
        </div>
      </div>
    </section>

    <section id="lead" class="final-cta section-wrap" aria-labelledby="final-cta-heading">
      <div class="final-cta__content">
        <span class="eyebrow"><span class="eyebrow-line" /> Начните с кабинета</span>
        <h2 id="final-cta-heading">Покупайте быстрее.<br><em>Считайте точнее.</em></h2>
        <p>Войдите по договору или оставьте заявку — менеджер подготовит доступ и коммерческие условия.</p>
        <div class="hero-actions">
          <NuxtLink :to="accountPath" class="button button--primary">{{ isAuthenticated ? 'Перейти в кабинет' : 'Войти в кабинет' }} <span>→</span></NuxtLink>
          <NuxtLink :to="primaryCatalogPath" class="text-link">Открыть каталог <span>↗</span></NuxtLink>
        </div>
      </div>
      <div class="final-cta__side">
        <button type="button" class="final-card" @click="showContactModal = true">
          <span>Заявка на доступ</span>
          <b>Обсудить условия</b>
          <small>Для компании и ИП</small>
          <i aria-hidden="true">→</i>
        </button>
        <div class="final-stamp" aria-hidden="true">PRICE<br>WEB<br><small>trade portal</small></div>
      </div>
    </section>

    <ManagerContactModal :show="showContactModal" @close="showContactModal = false" />
  </div>
</template>
