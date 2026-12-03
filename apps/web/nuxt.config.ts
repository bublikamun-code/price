// https://nuxt.com/docs/api/configuration/nuxt-config
// См. ARCHITECTURE_PLAN.md §3 (дизайн), SITEMAP.md §1 (роутинг/layouts).

// Номер счётчика Метрики: только цифры. Значение попадает в innerHTML тела
// скрипта, поэтому всё, что не цифры, стало бы исполняемым JS.
const rawMetrikaId = process.env.NUXT_PUBLIC_METRIKA_ID?.trim() ?? ''
const METRIKA_ID = /^\d{1,12}$/.test(rawMetrikaId) ? rawMetrikaId : ''

// Базовый путь приложения. '/' — обычный стенд (всё на своём origin).
// '/price' — публикация под префиксом (Tailscale Funnel path /price):
// роутер, ассеты и ссылки получают префикс, а API живёт на <base>/api/...,
// то есть тот же origin — cookie и CSRF работают без отдельного домена.
// Значение запекается на этапе сборки: app.baseURL — не runtimeConfig,
// поэтому NUXT_APP_BASE_URL должен попадать в docker build (см. Dockerfile).
const APP_BASE = (process.env.NUXT_APP_BASE_URL || '/').replace(/\/+$/, '') || '/'

export default defineNuxtConfig({
  compatibilityDate: '2025-01-01',
  // Devtools не должны попадать в прод-бандл: значение запекается на этапе
  // сборки, поэтому достаточно проверки NODE_ENV (nuxt build выставляет
  // production). В dev включаем всегда.
  devtools: { enabled: process.env.NODE_ENV !== 'production' },

  // SSR включён (Nuxt SSR через Nitro); для Telegram Mini App можно добавить nitro preset.
  ssr: true,

  modules: [
    '@nuxt/eslint',
    '@nuxtjs/tailwindcss',
    '@pinia/nuxt',
    '@nuxtjs/color-mode',
    '@nuxt/icon',
  ],

  // Иконки собираются на этапе сборки из локальных коллекций
  // @iconify-json/* (см. dependencies), а не догружаются в рантайме с
  // api.iconify.design: прод-CSP (infra/nginx/nginx.prod.conf) режет
  // connect-src до 'self', и <Icon> без данных отдавал бы наружу имя иконки
  // текстом. serverBundle: 'local' кладёт нужные иконки в серверный бандл,
  // scan:true — в клиентский, так что SSR и гидрация рисуют одно и то же.
  icon: {
    serverBundle: 'local',
    clientBundle: {
      // globInclude по умолчанию накрывает только .vue/.jsx/.tsx/.md, а у нас
      // есть иконки, названные только в .ts (массивы меню, composables). Без
      // их в глобе модуль собрал бы неполный набор, и эти иконки ушли бы в
      // api.iconify.design — то есть на прод вернулись бы иконки-имена.
      scan: {
        globInclude: ['**/*.{vue,ts,tsx,js,jsx,md,mdc,mdx}'],
        globExclude: ['node_modules', 'dist', 'build', 'coverage', 'test', 'tests', '.*'],
      },
      includeCustomCollections: true,
    },
  },

  // Tailwind подключается через модуль; конфиг в tailwind.config.ts
  css: [
    '~/assets/css/main.css',
    '~/assets/css/landing.css',
    '~/assets/css/landing-cabinet.css',
    '~/assets/css/public-brand.css',
  ],

  // pathPrefix: false — UI-примитивы из components/ui/select/ доступны как
  // <Select>/<SelectTrigger>, а не <UiSelectSelect*> (модель shadcn-vue)
  components: [
    // Keep the existing unprefixed shadcn-style names (Button, Dialog, ...).
    { path: '~/components', pathPrefix: false },
    // Also register UI primitives with their explicit Ui* aliases. Using an
    // explicit prefix avoids the scanner deduplicating this directory when
    // the parent components path is registered without prefixes.
    { path: '~/components/ui', prefix: 'Ui' },
  ],

  colorMode: {
    preference: 'light',
    fallback: 'light',
    classSuffix: '',
    // Trade starts from light and must not inherit a legacy dark preference.
    storageKey: 'trade-theme',
  },

  runtimeConfig: {
    // server-only
    apiBase: process.env.API_INTERNAL_BASE || 'http://api:8000',
    // public (доступно на клиенте)
    public: {
      // '' => относительные запросы через nginx (единый вход, §14)
      apiBase: process.env.NUXT_PUBLIC_API_BASE ?? 'http://localhost:8000',
      // Хосты, с которых разрешено грузить внешние фото (useProductPhoto).
      // Пусто = никакие: всё отдаётся через /api/v1/files/photo. Список нужен
      // только если в каталоге появятся photo_key с чужим доменом.
      imageAllowedHosts: (process.env.NUXT_PUBLIC_IMAGE_ALLOWED_HOSTS ?? '')
        .split(',')
        .map(host => host.trim().toLowerCase())
        .filter(Boolean),
    },
  },

  app: {
    // Публикация под префиксом (например /price): роутер, ассеты и ссылки
    // получают префикс, API — на <base>/api/... (тот же origin).
    baseURL: APP_BASE,
    head: {
      htmlAttrs: { lang: 'ru' },
      title: 'Клиентский портал',
      titleTemplate: '%s — Клиентский портал',
      meta: [
        { charset: 'utf-8' },
        { name: 'viewport', content: 'width=device-width, initial-scale=1, viewport-fit=cover' },
        { name: 'description', content: 'B2B-портал «Свет в доме»: каталог светотехники и электромонтажа, персональные цены по договору, заявки онлайн для юридических лиц и ИП.' },
      ],
      link: [
        // href абсолютный — Nuxt не префиксует такие строки сам, поэтому
        // префикс подставляем явно (при APP_BASE='/' остаётся как было).
        { rel: 'icon', type: 'image/svg+xml', href: `${APP_BASE}/favicon.svg` },
        // Шрифты: preconnect к обоим origin'ам, затем сам CSS. Раньше шрифты
        // приезжали через @import внутри main.css — это добавляло к
        // render-blocking цепочку лишний последовательный round-trip и ~0.3 с
        // потерянного preconnect. Теперь браузер находит <link> сразу в
        // исходном HTML, грузит его параллельно с CSS приложения, а preconnect
        // снимает отдельные TCP/TLS-рукопожатия с fonts.gstatic.com.
        { rel: 'preconnect', href: 'https://fonts.googleapis.com' },
        { rel: 'preconnect', href: 'https://fonts.gstatic.com', crossorigin: '' },
        { rel: 'stylesheet', href: 'https://fonts.googleapis.com/css2?family=IBM+Plex+Mono:wght@400;500;600&family=Manrope:wght@400;450;500;600;700;750;800&display=swap' },
      ],
        // Яндекс.Метрика: подключается только если задан NUXT_PUBLIC_METRIKA_ID.
        // ID подставляется в innerHTML тела скрипта, поэтому проверяем, что это
        // именно счётчик (только цифры) — иначе значение из окружения станет
        // исполняемым JS на каждой странице. Нецифровой ID → счётчик не ставится.
        ...(METRIKA_ID
          ? [{
              innerHTML: `(function(m,e,t,r,i,k,a){m[i]=m[i]||function(){(m[i].a=m[i].a||[]).push(arguments)};m[i].l=1*new Date();k=e.createElement(t),a=e.getElementsByTagName(t)[0],k.async=1,k.src=r,a.parentNode.insertBefore(k,a)})(window,document,"script","https://mc.yandex.ru/metrika/tag.js","ym");ym(${METRIKA_ID},"init",{clickmap:true,trackLinks:true,accurateTrackBounce:true,webvisor:true});`,
              tagPosition: 'bodyClose' as const,
            }]
          : []),
    },
  },

  typescript: {
    strict: true,
    shim: false,
  },

  experimental: {
    // Отключаем appManifest: виртуальный модуль #app-manifest периодически не
    // разрешается в dev-режиме (флакающий 500 на холодном старте). Эта фича
    // отвечает за клиентский префетч payload'ов роутов — для портала несущественна.
    appManifest: false,
  },

  // Только для `nuxt dev`: при NUXT_PUBLIC_API_BASE="" клиент шлёт запросы в
  // тот же origin, а на хосте их некому принять (в docker это делает nginx из
  // docker-compose). Проксируем /api на локальный API, иначе локальный стенд
  // отдаёт 404 и вход в кабинет невозможен. В production-сборку vite не входит.
  vite: {
    server: {
      proxy: {
        '/api': {
          target: process.env.API_INTERNAL_BASE || 'http://localhost:8000',
          changeOrigin: true,
        },
      },
    },
  },

  // Глобальные middleware (см. SITEMAP §1)
  // routeRules — ISR/кэширование по мере необходимости
})
