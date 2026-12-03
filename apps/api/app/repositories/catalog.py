"""Репозиторий каталога: запросы с фильтрами и пагинацией.

См. ARCHITECTURE_PLAN.md §6 (catalog endpoints), §5 (products).
Возвращает «сырые» строки; расчёт цен — в PricingService.
"""
import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal

from sqlalchemy import func, or_, select, text, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.catalog import (
    Brand,
    PriceHistory,
    PriceListVersion,
    Product,
    ProductPhoto,
    Series,
)
from app.models.enums import StockStatus
from app.models.pricing import UserBrand


@dataclass
class CatalogFilters:
    q: str | None = None
    brand_ids: Sequence[uuid.UUID] | None = None
    series_ids: Sequence[uuid.UUID] | None = None
    stock: StockStatus | None = None
    model: str | None = None  # атрибут «Щит распределительный» / «Щит мультимедиа» / «Аксессуары»

    def has_any(self) -> bool:
        return any([self.q, self.brand_ids, self.series_ids, self.stock, self.model])


def _like_escape(s: str) -> str:
    """Экранирует спецсимволы LIKE (\\, %, _), чтобы ввод искался буквально (M7)."""
    return s.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _apply_catalog_filters(stmt, filters: CatalogFilters):
    """Общая WHERE-логика каталога (список / счётчик / экспорт)."""
    if filters.q:
        pat = f"%{_like_escape(filters.q)}%"
        stmt = stmt.where(or_(Product.sku.ilike(pat), Product.name.ilike(pat)))
    if filters.brand_ids:
        stmt = stmt.where(Product.brand_id.in_(filters.brand_ids))
    if filters.series_ids:
        stmt = stmt.where(Product.series_id.in_(filters.series_ids))
    if filters.stock:
        stmt = stmt.where(Product.stock_status == filters.stock)
    if filters.model:
        stmt = stmt.where(Product.attributes["model"].as_string() == filters.model)
    return stmt


def _catalog_rows_stmt(user_id: uuid.UUID):
    """Базовый select каталога: товар + бренд/серия + скидка клиента.

    Фото товара: личное (первое ProductPhoto по sort_order/created_at),
    иначе — фото серии (у серий из одного фото это даёт разные фото товаров).
    """
    first_photo = (
        select(ProductPhoto.photo_key)
        .where(ProductPhoto.product_id == Product.id)
        .order_by(ProductPhoto.sort_order.asc(), ProductPhoto.created_at.asc())
        .limit(1)
        .scalar_subquery()
    )
    return (
        select(
            Product,
            Brand.id.label("brand_id"),
            Brand.name.label("brand_name"),
            Brand.slug.label("brand_slug"),
            Series.id.label("series_id"),
            Series.name.label("series_name"),
            func.coalesce(first_photo, Series.photo_key).label("photo_key"),
            UserBrand.discount_percent.label("discount_percent"),
        )
        .outerjoin(Brand, Brand.id == Product.brand_id)
        .outerjoin(Series, Series.id == Product.series_id)
        .outerjoin(
            UserBrand,
            (UserBrand.brand_id == Product.brand_id) & (UserBrand.user_id == user_id),
        )
        .where(Product.deleted_at.is_(None), Product.stock_status != StockStatus.ARCHIVED)
    )


async def fetch_catalog(
    db: AsyncSession,
    *,
    user_id: uuid.UUID,
    filters: CatalogFilters,
    sort: str = "name",
    limit: int = 50,
    offset: int = 0,
):
    """Список товаров с брендом/серией/скидкой клиента. Возвращает list[Row]."""
    stmt = _apply_catalog_filters(_catalog_rows_stmt(user_id), filters)

    # сортировка
    sort_map = {
        "name": Product.name.asc(),
        "-name": Product.name.desc(),
        "price": Product.base_price.asc(),
        "-price": Product.base_price.desc(),
        "sku": Product.sku.asc(),
    }
    stmt = stmt.order_by(sort_map.get(sort, Product.name.asc()), Product.id.asc())

    stmt = stmt.limit(limit).offset(offset)
    result = await db.execute(stmt)
    return result.all()


async def fetch_catalog_page(
    db: AsyncSession,
    *,
    user_id: uuid.UUID,
    filters: CatalogFilters,
    sort: str = "name",
    limit: int = 50,
    after: dict[str, str] | None = None,
):
    """Fetch one cursor page using the same visible catalog rows as v1.

    ``after`` contains the serialized key of the last item on the previous
    page.  Ordering is always extended by ``Product.id`` so a page boundary is
    deterministic even when the selected sort value is duplicated.
    """
    stmt = _apply_catalog_filters(_catalog_rows_stmt(user_id), filters)
    sort_map = {
        "name": (Product.name.asc(), Product.id.asc()),
        "-name": (Product.name.desc(), Product.id.desc()),
        "price": (Product.base_price.asc(), Product.id.asc()),
        "-price": (Product.base_price.desc(), Product.id.asc()),
        "sku": (Product.sku.asc(), Product.id.asc()),
    }
    order = sort_map.get(sort, sort_map["name"])
    stmt = stmt.order_by(*order)

    if after is not None:
        last_id = uuid.UUID(after["id"])
        last_value = after.get("value", "")
        if sort in {"name", "-name"}:
            comparator = (
                or_(
                    Product.name > last_value,
                    (Product.name == last_value) & (Product.id > last_id),
                )
                if sort == "name"
                else or_(
                    Product.name < last_value,
                    (Product.name == last_value) & (Product.id < last_id),
                )
            )
        elif sort in {"price", "-price"}:
            comparator = (
                or_(
                    Product.base_price > Decimal(last_value),
                    (Product.base_price == Decimal(last_value)) & (Product.id > last_id),
                )
                if sort == "price"
                else or_(
                    Product.base_price < Decimal(last_value),
                    (Product.base_price == Decimal(last_value)) & (Product.id > last_id),
                )
            )
        else:
            comparator = or_(
                Product.sku > last_value,
                (Product.sku == last_value) & (Product.id > last_id),
            )
        stmt = stmt.where(comparator)

    stmt = stmt.limit(limit)
    result = await db.execute(stmt)
    return result.all()


async def fetch_catalog_all(
    db: AsyncSession,
    *,
    user_id: uuid.UUID,
    filters: CatalogFilters,
):
    """Весь каталог под фильтры без пагинации (экспорт CSV/XLSX, §16 п.16).

    Та же WHERE-логика/джойны, что у ``fetch_catalog``, но без limit/offset —
    выгрузка отдаётся целиком в Celery-задачу экспорта. Строки те же:
    ``row[0]`` — ``Product``, плюс brand_name/series_name для колонок файла.
    """
    stmt = _apply_catalog_filters(_catalog_rows_stmt(user_id), filters).order_by(
        Product.name.asc(), Product.id.asc()
    )
    result = await db.execute(stmt)
    return result.all()


async def count_catalog(db: AsyncSession, *, filters: CatalogFilters) -> int:
    stmt = _apply_catalog_filters(
        select(func.count(Product.id)).where(
            Product.deleted_at.is_(None), Product.stock_status != StockStatus.ARCHIVED
        ),
        filters,
    )
    return int(await db.scalar(stmt) or 0)


async def get_by_sku(db: AsyncSession, sku: str) -> Product | None:
    return await db.scalar(
        select(Product).where(Product.sku == sku, Product.deleted_at.is_(None))
    )


async def get_visible_by_id(db: AsyncSession, product_id: uuid.UUID) -> Product | None:
    return await db.scalar(
        select(Product).where(
            Product.id == product_id,
            Product.deleted_at.is_(None),
            Product.stock_status != StockStatus.ARCHIVED,
        )
    )


async def get_catalog_row(db: AsyncSession, *, user_id: uuid.UUID, product_id: uuid.UUID):
    return (
        await db.execute(
            _catalog_rows_stmt(user_id).where(Product.id == product_id).limit(1)
        )
    ).first()


async def get_visible_by_sku(db: AsyncSession, sku: str) -> Product | None:
    return await db.scalar(
        select(Product).where(
            Product.sku == sku,
            Product.deleted_at.is_(None),
            Product.stock_status != StockStatus.ARCHIVED,
        )
    )


async def get_by_skus(db: AsyncSession, skus: Sequence[str]) -> dict[str, Product]:
    """Товары по списку артикулов одним IN-запросом (без удалённых).

    Для bulk-операций (§16 п.20-5): возвращает ``{sku: Product}``. Дубликаты
    артикулов в исходном списке схлопываются — каждая строка запроса
    разрешается своим обращением к dict.
    """
    if not skus:
        return {}
    res = await db.scalars(
        select(Product).where(Product.sku.in_(skus), Product.deleted_at.is_(None))
    )
    return {p.sku: p for p in res.all()}


async def get_by_skus_for_update(
    db: AsyncSession, skus: Sequence[str]
) -> dict[str, Product]:
    """Товары по артикулам одним IN-запросом с блокировкой строк (FOR UPDATE).

    Для оформления заявки (аудит 2026-09-06): проверка остатка и вставка
    заявки должны выполняться под блокировкой строк products — иначе два
    параллельных заказа читают один и тот же остаток и «продают» его дважды.
    ``ORDER BY id`` задаёт детерминированный порядок захвата блокировок
    (два конкурентных заказа не взаимоблокируются). Семантика как у
    ``get_by_skus``: ``{sku: Product}``, без удалённых.
    """
    if not skus:
        return {}
    res = await db.scalars(
        select(Product)
        .where(Product.sku.in_(skus), Product.deleted_at.is_(None))
        .order_by(Product.id)
        .with_for_update()
    )
    return {p.sku: p for p in res.all()}


async def get_by_ids_for_update(
    db: AsyncSession, product_ids: Sequence[uuid.UUID]
) -> dict[uuid.UUID, Product]:
    """Товары по UUID с блокировкой строк для manager availability check."""
    if not product_ids:
        return {}
    res = await db.scalars(
        select(Product)
        .where(Product.id.in_(product_ids), Product.deleted_at.is_(None))
        .order_by(Product.id)
        .with_for_update()
    )
    return {product.id: product for product in res.all()}


async def get_brand(db: AsyncSession, brand_id: uuid.UUID) -> Brand | None:
    return await db.scalar(select(Brand).where(Brand.id == brand_id))


async def get_series(db: AsyncSession, series_id: uuid.UUID) -> Series | None:
    return await db.scalar(select(Series).where(Series.id == series_id))


async def get_product_by_id(db: AsyncSession, product_id: uuid.UUID) -> Product | None:
    """Товар по PK без фильтра видимости (для manager-операций).

    ``get_visible_by_id`` прячет ARCHIVED/удалённые товары от клиентов, но
    менеджер вправе повесить сертификат и на архивную позицию — документ
    останется в архиве и после архивации (§16 п.38).
    """
    return await db.scalar(select(Product).where(Product.id == product_id))


# ----------------------------- фото товаров -----------------------------

async def list_product_photos(db: AsyncSession, product_id: uuid.UUID) -> list[str]:
    """S3-ключи дополнительных фото товара в порядке показа (sort_order, created_at)."""
    res = await db.scalars(
        select(ProductPhoto.photo_key)
        .where(ProductPhoto.product_id == product_id)
        .order_by(ProductPhoto.sort_order, ProductPhoto.created_at)
    )
    return list(res.all())


async def get_product_photo(
    db: AsyncSession, *, product_id: uuid.UUID, photo_key: str
) -> ProductPhoto | None:
    """Фото товара по ключу (проверка принадлежности товару — в сервисе/роутере)."""
    return await db.scalar(
        select(ProductPhoto).where(
            ProductPhoto.product_id == product_id, ProductPhoto.photo_key == photo_key
        )
    )


async def add_product_photo(
    db: AsyncSession, *, product_id: uuid.UUID, photo_key: str
) -> ProductPhoto:
    photo = ProductPhoto(product_id=product_id, photo_key=photo_key)
    db.add(photo)
    await db.flush()
    return photo


async def delete_product_photo(db: AsyncSession, photo: ProductPhoto) -> None:
    await db.delete(photo)
    await db.flush()


async def fetch_filters(db: AsyncSession) -> dict:
    """Доступные значения фильтров (бренды, серии, статусы)."""
    brands = (
        await db.execute(
            select(Brand.id, Brand.name).order_by(Brand.name)
        )
    ).all()
    series = (
        await db.execute(
            select(Series.id, Series.name, Series.brand_id).order_by(Series.name)
        )
    ).all()
    stocks = (
        await db.execute(
            select(Product.stock_status)
            .where(Product.deleted_at.is_(None), Product.stock_status != StockStatus.ARCHIVED)
            .distinct()
        )
    ).all()
    visible = Product.deleted_at.is_(None), Product.stock_status != StockStatus.ARCHIVED
    models = (
        await db.execute(
            select(Product.attributes["model"].as_string())
            .where(*visible, Product.attributes["model"].is_not(None))
            .distinct()
        )
    ).scalars().all()
    models = sorted(m for m in models if m)
    return {
        "brands": [{"id": str(b.id), "name": b.name} for b in brands],
        "series": [
            {"id": str(s.id), "name": s.name, "brand_id": str(s.brand_id)} for s in series
        ],
        "stock": [s[0].value for s in stocks],
        "models": list(models),
    }


async def fetch_price_history(
    db: AsyncSession, product_id: uuid.UUID, limit: int = 50
):
    stmt = (
        select(PriceHistory)
        .where(PriceHistory.product_id == product_id)
        .order_by(PriceHistory.changed_at.desc())
        .limit(limit)
    )
    result = await db.execute(stmt)
    return result.scalars().all()


# ----------------------------- write-хелперы -----------------------------
# Используются seed-скриптами и (в будущем) импортом прайса (Этап 4).
# get_or_create/upsert — idempotent: безопасны к повторному запуску.


def _slugify(name: str) -> str:
    return name.lower().strip().replace(" ", "-")


# Префикс ключей обработанных фото серий в S3 (§10, §16 п.17):
# ``photos-series/{stem}.webp`` / ``photos-series/{stem}_thumb.webp``.
# Значение ``photo_key`` без этого префикса — «сырое» имя файла из колонки
# ``series_photo`` CSV (например ``serie_a.jpg``), оно остаётся до тех пор,
# пока ZIP с фото не зальёт настоящий webp-ключ.
PHOTO_KEY_PREFIX = "photos-series/"


def is_raw_photo_key(photo_key: str | None) -> bool:
    """True, если ``photo_key`` — сырьё имя из CSV, а не webp-ключ из photo-ZIP."""
    return not photo_key or not photo_key.startswith(PHOTO_KEY_PREFIX)


async def get_or_create_brand(
    db: AsyncSession, *, name: str, slug: str | None = None
) -> Brand:
    slug = slug or _slugify(name)
    brand = await db.scalar(select(Brand).where(Brand.slug == slug))
    if brand is not None:
        return brand
    brand = Brand(name=name, slug=slug)
    db.add(brand)
    await db.flush()
    return brand


async def get_or_create_series(
    db: AsyncSession,
    *,
    name: str,
    brand_id: uuid.UUID,
    photo_key: str | None = None,
) -> Series:
    """Найти/создать серию по ``(name, brand_id)``.

    ``photo_key`` — «сырое» имя файла из колонки ``series_photo`` CSV (§7,
    §16 п.17): сохраняется при создании серии и дозаполняет существующую,
    только пока там нет обработанного webp-ключа (``photos-series/…``) —
    готовое фото из ZIP импорт CSV не перезаписывает.
    """
    series = await db.scalar(
        select(Series).where(Series.name == name, Series.brand_id == brand_id)
    )
    if series is not None:
        # Дозаполняем фото, если ранее серия была без него или с сырым именем.
        if photo_key and is_raw_photo_key(series.photo_key):
            series.photo_key = photo_key
            await db.flush()
        return series
    series = Series(name=name, brand_id=brand_id, photo_key=photo_key)
    db.add(series)
    await db.flush()
    return series


async def upsert_product(
    db: AsyncSession,
    *,
    sku: str,
    name: str,
    brand_id: uuid.UUID | None,
    series_id: uuid.UUID | None,
    base_price,
    attributes: dict | None = None,
    stock_status: StockStatus = StockStatus.IN_STOCK,
    price_list_version_id: uuid.UUID | None = None,
    override_price: Decimal | None = None,
    update_override: bool = False,
    stock_qty: int | None = None,
    update_stock_qty: bool = False,
    update_attributes: bool = True,
    update_brand: bool = True,
    update_series: bool = True,
) -> tuple[Product, bool]:
    """Создать или обновить товар по ``sku`` (среди не удалённых).

    Возвращает ``(product, created)``. Матч — по артикулу среди активных
    (deleted_at IS NULL). При обновлении перезаписывает поля из источника.

    ``override_price`` (§8, §16 п.3): обновляется только когда
    ``update_override=True`` (т.е. CSV дал ``discount_price``). Иначе ранее
    заданное менеджером значение сохраняется — импорт не разрушает ручные скидки.

    ``attributes`` (§5, §16 п.47): обновляется только когда
    ``update_attributes=True``. Прайс-CSV колонки характеристик не содержит
    (§7.1) — характеристики наполняются выгрузкой поставщика или вручную.
    Раньше ``product.attributes = attributes or {}`` затирал их при каждом
    импорте прайса: товар, попавший в CSV, терял заполненные характеристики.
    Флаг отделён от значения, потому что «характеристик нет» (None) и
    «характеристики стёрты» (пустой dict) — разные намерения.

    ``brand_id``/``series_id`` — то же правило для привязки товара: обновляются
    только когда ``update_brand``/``update_series`` раны True. CSV без колонок
    ``brand``/``series`` (§7.1) не должен уводить существующий товар в бренд
    «Прочее» и отвязывать от серии (§16 п.47). Для нового товара значения
    применяются в любом случае — создавать его не с чем.
    """
    product = await db.scalar(
        select(Product).where(Product.sku == sku, Product.deleted_at.is_(None))
    )
    if product is not None:
        product.name = name
        if update_brand:
            product.brand_id = brand_id
        if update_series:
            product.series_id = series_id
        product.base_price = base_price
        if update_attributes:
            product.attributes = attributes or {}
        product.stock_status = stock_status
        product.price_list_version_id = price_list_version_id
        if update_override:
            product.override_price = override_price
        if update_stock_qty:
            product.stock_qty = stock_qty
        await db.flush()
        return product, False
    product = Product(
        sku=sku,
        name=name,
        brand_id=brand_id,
        series_id=series_id,
        base_price=base_price,
        attributes=attributes or {},
        stock_status=stock_status,
        price_list_version_id=price_list_version_id,
        override_price=override_price if update_override else None,
        stock_qty=stock_qty if update_stock_qty else None,
    )
    db.add(product)
    await db.flush()
    return product, True


async def archive_missing(db: AsyncSession, *, keep_skus: set[str]) -> int:
    """Soft-delete товаров, чей ``sku`` не входит в ``keep_skus`` (§7.2 шаг 4).

    Режим ``ARCHIVE_MISSING``: помечаем ``deleted_at=now()`` и
    ``stock_status=ARCHIVED``. Возвращает кол-во затронутых строк.
    Пустой ``keep_skus`` намеренно не архивирует весь каталог — для полной
    очистки используйте отдельный инструмент (защита от случайного вытирания).
    """
    if not keep_skus:
        return 0
    stmt = (
        update(Product)
        .where(Product.deleted_at.is_(None), Product.sku.notin_(keep_skus))
        .values(deleted_at=func.now(), stock_status=StockStatus.ARCHIVED)
    )
    result = await db.execute(stmt)
    await db.flush()
    return int(result.rowcount or 0)


async def add_price_history(
    db: AsyncSession,
    *,
    product_id: uuid.UUID,
    base_price,
    override_price: Decimal | None,
    price_list_version_id: uuid.UUID | None = None,
) -> None:
    """Записать снимок цены товара при импорте (§16.1 фича J).

    История пишется всегда при upsert из прайс-листа — основа для будущего
    ``PRICE_CHANGED_DIGEST`` (Этап 6) и аудита изменений цен.
    """
    db.add(
        PriceHistory(
            product_id=product_id,
            base_price=base_price,
            override_price=override_price,
            price_list_version_id=price_list_version_id,
        )
    )
    await db.flush()


# ----------------------------- price-list versions -----------------------------

async def fetch_price_list_versions(
    db: AsyncSession, *, limit: int, offset: int
) -> tuple[list[PriceListVersion], int]:
    """Список версий импорта (новые первыми) + общее кол-во."""
    total = await db.scalar(select(func.count(PriceListVersion.id)))
    stmt = (
        select(PriceListVersion)
        .order_by(PriceListVersion.created_at.desc())
        .limit(limit)
        .offset(offset)
    )
    rows = (await db.scalars(stmt)).all()
    return list(rows), int(total or 0)


async def get_price_list_version(
    db: AsyncSession, version_id: uuid.UUID
) -> PriceListVersion | None:
    return await db.scalar(
        select(PriceListVersion).where(PriceListVersion.id == version_id)
    )


# ----------------------------- rollback версии -----------------------------

# Restore: последним (changed_at DESC) «чужим» снапшотом вернуть цены и версию.
_RESTORE_SQL = text("""
    WITH last_snapshot AS (
        SELECT DISTINCT ON (ph.product_id)
               ph.product_id, ph.base_price, ph.override_price,
               ph.price_list_version_id
        FROM price_history ph
        WHERE ph.price_list_version_id != :vid
          -- push-down: DISTINCT ON только по товарам версии (иначе full scan
          -- истории); индекс ix_price_history_product_time ведёт поиск
          AND ph.product_id IN (
              SELECT id FROM products WHERE price_list_version_id = :vid
          )
        ORDER BY ph.product_id, ph.changed_at DESC
    )
    UPDATE products p
    SET base_price = ls.base_price,
        override_price = ls.override_price,
        price_list_version_id = ls.price_list_version_id,
        updated_at = now()
    FROM last_snapshot ls
    WHERE p.id = ls.product_id
      AND p.price_list_version_id = :vid
      AND p.deleted_at IS NULL
""")

# Archive: товары версии без «чужих» снапшотов (впервые появились в ней).
_ARCHIVE_SQL = text("""
    UPDATE products p
    SET deleted_at = now(),
        stock_status = 'ARCHIVED',
        updated_at = now()
    WHERE p.price_list_version_id = :vid
      AND p.deleted_at IS NULL
      AND NOT EXISTS (
          SELECT 1 FROM price_history ph
          WHERE ph.product_id = p.id
            AND ph.price_list_version_id != :vid
      )
""")


async def rollback_version(
    db: AsyncSession, version_id: uuid.UUID
) -> tuple[int, int]:
    """Откат версии прайса на уровне каталога (§16 п.14), set-based SQL.

    Два statement'а, порядок важен (restore первым — восстановленные товары
    перестают принадлежать версии и в archive не попадают):
      1. restore — товарам версии ``version_id`` (не удалённым), у которых есть
         снапшот ``price_history`` другой версии, вернуть ``base_price`` /
         ``override_price`` последнего такого снапшота и его версию;
      2. archive — товарам версии без снапшотов других версий (впервые
         появились в ней) — soft-delete: ``deleted_at=now()``,
         ``stock_status='ARCHIVED'``.

    Возвращает ``(restored, archived)``. Не коммитит — транзакцией владеет
    сервис (``services.price_list_import.rollback_version``).
    """
    restore = await db.execute(_RESTORE_SQL, {"vid": version_id})
    restored = int(restore.rowcount or 0)

    archive = await db.execute(_ARCHIVE_SQL, {"vid": version_id})
    archived = int(archive.rowcount or 0)

    await db.flush()
    return restored, archived

