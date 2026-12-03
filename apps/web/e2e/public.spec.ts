import { expect, test } from '@playwright/test'
import { appPath, appPathRegExp, goto, waitForHydration } from './support/nav'

// ============================================================
//  Публичная витрина — то, что видит анонимный посетитель.
//  Ни авторизации, ни сидов тут не нужно: страницы должны открываться
//  и корректно «успокаиваться» из состояния загрузки при любом состоянии БД.
//
//  Каталог товаров (/catalog) и карточка товара закрыты middleware: 'auth'
//  (см. pages/catalog/index.vue), поэтому проверяются в catalog.spec.ts
//  уже после входа.
// ============================================================

/** Секция/панель, которая прямо сейчас грузит данные. */
const busy = (page: import('@playwright/test').Page) => page.locator('[aria-busy="true"]')

test.describe('главная страница', () => {
  test('@smoke витрина открывается анонимному посетителю', async ({ page }) => {
    await goto(page, '/')

    await expect(page.getByRole('heading', { level: 1 })).toHaveText(/закупщика/i)
    // Русскоязычный портал: язык документа задаётся в nuxt.config → app.head.
    await expect(page.locator('html')).toHaveAttribute('lang', 'ru')

    // Главная не должна подсовывать гостю редирект на форму входа:
    // витрина публична, вход — по кнопке. Путь сравниваем с учётом
    // базового префикса публикации (`/price` в штатной сборке).
    expect(new URL(page.url()).pathname).toBe(appPath('/'))

    // CTA отрисован в десктопной и мобильной версии hero — два одинаковых
    // доступных имени. Это норма для адаптива, поэтому берём первую.
    const cta = page.getByRole('link', { name: /Открыть каталог/i }).first()
    await expect(cta).toBeVisible()
    await expect(cta).toHaveAttribute('href', appPathRegExp('brands', 'catalog', 'manager'))
  })

  test('@smoke витрина доходит от загрузки до итогового состояния', async ({ page }) => {
    await goto(page, '/')

    // Состав каталога приезжает с /api/v1/public/brands: пока грузим — aria-busy,
    // после — либо карточки брендов, либо честное «каталог недоступен».
    const portfolio = page.locator('[aria-labelledby="portfolio-heading"]')
    await expect(portfolio).toBeVisible()
    await expect(portfolio.locator('[aria-busy="true"]')).toHaveCount(0)

    // Подпись под героем не должна навсегда застрять в «Загружаем…».
    await expect(page.getByText('Загружаем актуальный состав каталога')).toHaveCount(0)
    await expect(
      page.getByText(/позиций в открытом каталоге|Каталог временно недоступен/i).first(),
    ).toBeVisible()

    // Витрина обязана доехать до конца: «сырых» skeletons не остаётся.
    await expect(busy(page)).toHaveCount(0)
  })
})

test.describe('публичные разделы', () => {
  test('@smoke каталог брендов открывается и выходит из загрузки', async ({ page }) => {
    await goto(page, '/brands')

    // H1 собран из двух строк через <br> — текст склеивается без пробела,
    // поэтому сверяем регуляркой, а не точной строкой.
    await expect(page.getByRole('heading', { level: 1 })).toHaveText(/Каталоги\s*брендов/i)

    // Либо список брендов, либо осмысленное пустое состояние — но не скелетоны.
    await expect(busy(page)).toHaveCount(0)
    await expect(
      page
        .locator('.brand-card')
        .first()
        .or(page.getByText('Скоро здесь появятся каталоги')),
    ).toBeVisible()
  })

  test('@smoke витрина брендов показывает карточки со счётчиками', async ({ page }) => {
    await goto(page, '/brands')

    const grid = page.locator('.brand-grid')
    await expect(grid).toBeVisible()
    await expect(busy(page)).toHaveCount(0)

    const cards = grid.locator('.brand-card')
    const count = await cards.count()
    if (count === 0) {
      // Пустой каталог — честное состояние, а не сломанная вёрстка.
      await expect(page.getByText('Скоро здесь появятся каталоги')).toBeVisible()
      return
    }

    // Карточка бренда: название, счётчики и переход на страницу бренда.
    const card = cards.first()
    await expect(card.locator('.brand-card__title')).not.toBeEmpty()
    await expect(card.locator('.brand-chip').first()).toBeVisible()
    // href — /<base>/brands/<slug>: slug кириллицей кодируется, поэтому
    // сверяем только префикс пути, а не точный адрес.
    await expect(card).toHaveAttribute('href', new RegExp(`^${appPath('/brands')}/`))
  })

  test('@smoke поиск по брендам фильтрует витрину', async ({ page }) => {
    await goto(page, '/brands')
    // Гидрация Nuxt: без неё v-model поля не подписан и поиск не отработает.
    await waitForHydration(page)

    const search = page.getByPlaceholder('Найти бренд по названию')
    await expect(search).toBeVisible()

    const cards = page.locator('.brand-card')
    const total = await cards.count()
    if (total === 0) return

    // Вводим заведомо несуществующее имя — витрина должна честно сказать
    // «ничего не нашлось», а не молча показать все бренды.
    await search.fill('бренд-которого-нет-xyz')
    await expect(page.getByText('Ничего не нашлось')).toBeVisible({ timeout: 15_000 })
    await expect(cards).toHaveCount(0)

    // Кнопка сброса возвращает полный список.
    await page.getByRole('button', { name: 'Сброс' }).click()
    await expect(cards).toHaveCount(total)
  })

  test('@smoke страница бренда показывает серии, номенклатуру и CTA', async ({ page }) => {
    await goto(page, '/brands')
    // H1 собран из двух строк через <br> — текст склеивается без пробела,
    // поэтому сверяем регуляркой, а не точной строкой.
    await expect(page.getByRole('heading', { level: 1 })).toHaveText(/Каталоги\s*брендов/i)

    const cards = page.locator('.brand-card')
    const count = await cards.count()
    if (count === 0) return

    // Идём в бренд, у которого есть номенклатура: пустой бренд откроет
    // заглушку «Бренд не найден» и не проверит ни серий, ни CTA.
    let target = cards.first()
    for (let i = 0; i < count; i++) {
      const chips = await cards.nth(i).locator('.brand-chip').allInnerTexts()
      if (chips.some((chip) => /позици/i.test(chip) && !/^0\s/.test(chip.trim()))) {
        target = cards.nth(i)
        break
      }
    }

    await target.click()
    // waitForURL сверяет полный URL, а не путь: префикс публикации лежит
    // в pathname, поэтому сравниваем именно его.
    await page.waitForURL(
      (url) => new URL(url).pathname.startsWith(`${appPath('/brands')}/`),
    )

    await expect(page.getByRole('heading', { level: 1 })).not.toBeEmpty()
    await expect(busy(page)).toHaveCount(0)

    // Либо есть серии с номенклатурой, либо честное «номенклатура уточняется».
    await expect(
      page.locator('.brand-series').first()
        .or(page.getByText('Бренд не найден'))
        .or(page.getByText('Номенклатура уточняется')),
    ).toBeVisible()

    // Ссылка на PDF-каталог: путь с префиксом публикации, иначе 404.
    const pdf = page.getByRole('link', { name: /Скачать каталог PDF/i }).first()
    await expect(pdf).toBeVisible()
    await expect(pdf).toHaveAttribute('href', appPathRegExp('api/v1/public/catalog.pdf'))
  })

  test('@smoke лента новостей открывается и выходит из загрузки', async ({ page }) => {
    await goto(page, '/news')

    await expect(page.getByRole('heading', { level: 1 })).toHaveText('Новости')

    await expect(busy(page)).toHaveCount(0)
    // Либо карточки новостей, либо явное «пока нет» — оба состояния осмысленны.
    await expect(
      page.getByText('Новостей пока нет').first()
        .or(page.locator('main a').first()),
    ).toBeVisible()
  })

  test('политика конфиденциальности доступна без входа', async ({ page }) => {
    await goto(page, '/privacy')

    await expect(page.getByRole('heading', { level: 1 })).toHaveText(
      'Политика конфиденциальности',
    )
    expect(new URL(page.url()).pathname).toBe(appPath('/privacy'))
  })
})